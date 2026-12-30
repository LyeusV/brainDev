"""Codex: `codex app-server` (https://learn.chatgpt.com/docs/app-server), one process for each turn; the thread goes on with thread/resume.
Its own permission presets; none chosen: what the user's Codex settings say."""

import os
import threading
from pathlib import Path

from agent import give, journal, routines
from agent.job import Failed, Job, find, picture, withFiles
from agent.rpc import Rpc, guarded, look

NAME, NOW = "Codex", True  # NOW: takes a message while it works
# mode: (approvalPolicy, sandbox for thread/start and thread/resume, sandboxPolicy for turn/start)
PRESETS = {"read-only": ("on-request", "read-only", {"type": "readOnly"}), "auto": ("on-request", "workspace-write", {"type": "workspaceWrite"}),
           "full-access": ("never", "danger-full-access", {"type": "dangerFullAccess"})}
MODES = [{"id": "read-only", "name": "Read only"}, {"id": "auto", "name": "Auto"}, {"id": "full-access", "name": "Full access", "danger": True}]
CLIENT = {"clientInfo": {"name": "brain", "title": "brain", "version": "1"}}


def hello(rpc: Rpc) -> None:
    rpc.call("initialize", CLIENT, 30)
    rpc.notify("initialized", {})


def options(cwd: str) -> dict:
    def run(rpc: Rpc) -> list[dict]:
        hello(rpc)
        return [m for m in rpc.call("model/list", {}, 30).get("data", []) if isinstance(m, dict) and not m.get("hidden")]
    models = look(cwd, [find("codex"), "app-server"], False, run)
    out = [{"id": m["id"], "name": m.get("displayName") or m["id"], "efforts": [e["reasoningEffort"] for e in m.get("supportedReasoningEfforts", [])]} for m in models]
    return {"models": out, "efforts": max((m["efforts"] for m in out), key=len, default=[]), "modes": MODES}


def limits(cwd: str) -> list[dict]:
    """How much of the subscription is used: [{of: session | week, model, used (percent), resets}]."""
    def run(rpc: Rpc) -> dict:
        hello(rpc)
        return rpc.call("account/rateLimits/read", None, 30).get("rateLimits") or {}
    now = look(cwd, [find("codex"), "app-server"], False, run)
    return [{"of": "session" if (x.get("windowDurationMins") or 0) <= 1440 else "week", "model": "", "used": round(x.get("usedPercent") or 0), "resets": int(x.get("resetsAt") or 0)}
            for x in (now.get("primary"), now.get("secondary")) if isinstance(x, dict)]


def listed(rpc: Rpc, thread: str = "") -> list[dict]:
    found = rpc.call("mcpServerStatus/list", {"limit": 100, **({"threadId": thread} if thread else {})}, 60).get("data", [])
    return [{"name": s["name"], "ok": s.get("authStatus") != "notLoggedIn", "tools": sorted(s.get("tools") or {})} for s in found if isinstance(s, dict) and s.get("name")]


def servers(cwd: str) -> list[dict]:
    """Its MCP servers: [{name, ok, tools}]."""
    def run(rpc: Rpc) -> list[dict]:
        hello(rpc)
        return [s for s in listed(rpc) if s["name"] != give.SERVER]
    return look(cwd, [find("codex"), "app-server"], False, run)


def ruled(rule: dict, there: list[dict]) -> dict:
    """The settings of a routine: only the web and the MCP tools that were chosen, and these without a question."""
    out = {"web_search": "live" if routines.WEB in rule["may"] else "disabled"}
    for s in there:
        chosen = [t for t in s["tools"] if routines.allows(rule, s["name"], t)]
        key = f'mcp_servers."{s["name"]}"' if not s["name"].replace("-", "").replace("_", "").isalnum() else f"mcp_servers.{s['name']}"
        out.update({f"{key}.enabled": True, f"{key}.enabled_tools": chosen, f"{key}.default_tools_approval_mode": "approve"} if chosen else {f"{key}.enabled": False})
    return out


def run(job: Job) -> None:
    exe = find("codex")
    if not exe:
        raise Failed("codex is not installed here")
    over, state = threading.Event(), {"turn": "", "error": "", "status": ""}
    said = set()

    def heard(method: str, p: dict) -> None:
        if p.get("threadId") not in (None, job.native):
            return  # a thread of a subagent
        item = p.get("item") or {}
        kind, ident = item.get("type"), item.get("id") or p.get("itemId") or ""
        if method == "item/agentMessage/delta":
            said.add(ident)
            job.piece("text", ident, p.get("delta", ""))
        elif method in ("item/reasoning/summaryTextDelta", "item/reasoning/textDelta"):
            job.piece("think", ident, p.get("delta", ""))
        elif method == "item/started" and kind in SHOWN:
            job.tool(ident, *SHOWN[kind](item))
        elif method == "item/completed" and kind == "agentMessage" and ident not in said:
            job.piece("text", ident, item.get("text", ""))
        elif method == "item/completed" and kind in SHOWN:
            job.toolEnd(ident, item.get("status") not in ("failed", "declined"), result(item))
        elif method == "error" and not p.get("willRetry"):
            state["error"] = (p.get("error") or {}).get("message", "error")
            if (p.get("error") or {}).get("codexErrorInfo") == "usageLimitExceeded":
                job.limited = 0
        elif method == "error":
            job.add("note", text=(p.get("error") or {}).get("message", ""))
        elif method == "turn/completed":
            turn = p.get("turn") or {}
            state["status"] = turn.get("status", "")
            state["error"] = (turn.get("error") or {}).get("message", "") or state["error"]
            if (turn.get("error") or {}).get("codexErrorInfo") == "usageLimitExceeded":
                job.limited = 0
            over.set()

    def begin(rpc: Rpc, command: list[str], method: str, params: dict) -> dict | None:
        """With the tool for files; a Codex that does not take it this way works without."""
        tool = {"command": command[0], "args": command[1:], "tool_timeout_sec": 120, "default_tools_approval_mode": "approve"}
        more = ruled(job.rule, listed(rpc)) if job.rule else {}
        try:
            return rpc.call(method, {**params, "config": {f"mcp_servers.{give.SERVER}": tool, **more}}, 60, job.stopped.is_set)
        except Failed:
            if rpc.ended or job.rule:  # never without its limits
                raise
            return rpc.call(method, params, 60, job.stopped.is_set)

    rpc = Rpc(job.start([exe, "app-server"]), heard, lambda method, p: asked(job, method, p), False, job.sound)

    def work(tool: list[str]) -> None:
        hello(rpc)
        policy, sandbox, turnSandbox = PRESETS.get(("auto" if job.rule["writes"] else "read-only") if job.rule else job.mode, ("", "", None))
        more = {"cwd": job.cwd, **({"approvalPolicy": policy, "sandbox": sandbox} if policy else {}), **({"model": job.model} if job.model else {}),
                **({"approvalsReviewer": "user"} if job.rule else {})}  # in a routine nobody approves, no other model either
        if job.native:
            out = begin(rpc, tool, "thread/resume", {"threadId": job.native, "excludeTurns": True, **more})
        else:
            out = begin(rpc, tool, "thread/start", more)
            job.setNative(((out or {}).get("thread") or {}).get("id"))
        if job.stopped.is_set():
            return
        job.really((out or {}).get("model"), job.effort or (out or {}).get("reasoningEffort"))
        parts = content(job.prompt, job.files)
        out = rpc.call("turn/start", {"threadId": job.native, "input": parts, "cwd": job.cwd, **({"model": job.model} if job.model else {}),
                                      **({"effort": job.effort} if job.effort else {}), **({"approvalPolicy": policy, "sandboxPolicy": turnSandbox} if policy else {})})
        turn = (out.get("turn") or {}).get("id", "")

        def hand(ident: str, text: str, files: list[str]) -> bool:
            if over.is_set():
                return False
            try:
                rpc.call("turn/steer", {"threadId": job.native, "expectedTurnId": turn, "input": content(text, files)})
            except Failed:  # the turn was over
                return False
            job.took(ident)
            return True
        job.hand = hand
        while not over.wait(0.25):
            if job.stopped.is_set():
                rpc.begin("turn/interrupt", {"threadId": job.native, "turnId": turn})
                over.wait(6)
                return
            if rpc.ended:
                raise Failed("")
        if state["status"] not in ("completed", "interrupted"):
            raise Failed(state["error"] or state["status"])
    with give.tool(job) as tool:
        guarded(job, lambda: work(tool))


def content(text: str, files: list[str]) -> list[dict]:
    return [{"type": "text", "text": withFiles(text, files)}, *({"type": "localImage", "path": f} for f in files if picture(f))]


def commands(cwd: str) -> list[dict]:
    """Its skills: named with "$" in a message. The commands of its terminal are not there outside of it."""
    def run(rpc: Rpc) -> list:
        hello(rpc)
        return rpc.call("skills/list", {"cwds": [cwd]}, 30).get("data", [])
    found = {s["name"]: s for d in look(cwd, [find("codex"), "app-server"], False, run) for s in d.get("skills", []) if isinstance(s, dict) and s.get("name") and s.get("enabled", True)}
    return [{"name": "$" + n, "about": journal.short(str(s.get("shortDescription") or s.get("description") or ""), 200)} for n, s in sorted(found.items())]


SHOWN = {
    "commandExecution": lambda i: ("shell", i.get("command", ""), i.get("command", "")),
    "fileChange": lambda i: ("edit", ", ".join(c.get("path", "") for c in i.get("changes", [])), "\n".join(c.get("diff", "") for c in i.get("changes", []))),
    "mcpToolCall": lambda i: (f"{i.get('server')} {i.get('tool')}", "", i.get("arguments")),
    "dynamicToolCall": lambda i: (str(i.get("tool")), "", i.get("arguments")),
    "webSearch": lambda i: ("web search", i.get("query", ""), ""),
    "collabAgentToolCall": lambda i: ("agent", journal.cut(i.get("prompt") or "", 200), i.get("prompt") or ""),
}


def result(item: dict) -> str:
    if item.get("type") == "commandExecution":
        return item.get("aggregatedOutput") or ""
    if item.get("type") == "fileChange":
        return "\n".join(c.get("diff", "") for c in item.get("changes", []))
    out = item.get("result") or item.get("error") or ""
    return out if isinstance(out, str) else journal.cut(out)


def asked(job: Job, method: str, p: dict) -> dict | None:
    if method in ("item/commandExecution/requestApproval", "item/fileChange/requestApproval"):
        command = method.startswith("item/command")
        a = job.ask("permission", tool="shell" if command else "edit", title=journal.cut(p.get("command") or p.get("reason") or "", 300),
                    text=journal.cut("\n".join(x for x in (p.get("command") or "", p.get("reason") or "", f"in {p['cwd']}" if p.get("cwd") else "") if x)),
                    options=[{"id": "accept", "kind": "allow"}, {"id": "acceptForSession", "kind": "always"}, {"id": "decline", "kind": "deny"}])
        return {"decision": a["option"] if a and a.get("option") in ("accept", "acceptForSession", "decline") else "cancel" if a is None else "decline"}
    if method == "item/permissions/requestApproval":
        a = job.ask("permission", tool="permissions", title=p.get("reason") or "", text=journal.cut(p.get("permissions") or ""),
                    options=[{"id": "allow", "kind": "allow"}, {"id": "deny", "kind": "deny"}])
        return {"permissions": (p.get("permissions") or {}) if a and a.get("option") == "allow" else {}, "scope": "turn"}
    if method == "item/tool/requestUserInput":
        a = job.ask("questions", questions=[{"id": q.get("id", ""), "question": q.get("question", ""), "header": q.get("header", ""), "multi": False,
                                             "options": [{"label": o.get("label", ""), "description": o.get("description", "")} for o in q.get("options") or []]}
                                            for q in p.get("questions", [])])
        return {"answers": {k: {"answers": v} for k, v in ((a or {}).get("answers") or {}).items()}}
    if method == "mcpServer/elicitation/request":
        return {"action": "decline"}
    return None


# ---- sessions of the terminal ----
def past(cwd: str = "", limit: int = 15) -> list[dict]:
    """The newest sessions of this folder, of all folders without one."""
    def run(rpc: Rpc) -> list[dict]:
        hello(rpc)
        found, cursor = [], None
        while len(found) < limit:
            out = rpc.call("thread/list", {**({"cwd": cwd} if cwd else {}), "limit": min(100, limit - len(found)), "sortKey": "updated_at", **({"cursor": cursor} if cursor else {})}, 30)
            found += out.get("data", [])
            if not (cursor := out.get("nextCursor")) or not out.get("data"):
                break
        return [{"native": x["id"], "title": journal.short(x.get("name") or x.get("preview") or ""), "at": int(x.get("updatedAt") or 0), "cwd": cwd or x.get("cwd") or ""} for x in found]
    return [x for x in look(cwd or str(Path.home()), [find("codex"), "app-server"], False, run) if x["title"]]


def known(cwd: str, native: str) -> dict:
    """What is known of one session: {title, named, model, effort}; which model it has is told when it goes on."""
    def run(rpc: Rpc) -> dict:
        hello(rpc)
        return rpc.call("thread/read", {"threadId": native}, 30).get("thread") or {}
    name = look(cwd, [find("codex"), "app-server"], False, run).get("name") or ""
    return {"title": journal.short(name), "named": bool(name), "model": "", "effort": ""}


def resume(native: str) -> list[str]:
    return [find("codex") or "", "resume", native]


def told(cwd: str, native: str) -> list[tuple]:
    """All that was said and done in it: [(user or text, words, ""), (tool, {name, title, input}, id), (toolEnd, {ok, out}, id)]."""
    def run(rpc: Rpc) -> list:
        hello(rpc)
        out = []
        for turn in (rpc.call("thread/read", {"threadId": native, "includeTurns": True}, 60).get("thread") or {}).get("turns", []):
            for i in turn.get("items", []):
                kind = i.get("type")
                if kind == "userMessage" and (text := "\n".join(c.get("text", "") for c in i.get("content", []))):
                    out.append(("user", text, ""))
                elif kind == "agentMessage" and i.get("text"):
                    out.append(("text", i["text"], ""))
                elif kind in SHOWN and i.get("id"):
                    name, title, data = SHOWN[kind](i)
                    out += [("tool", {"name": name, "title": title, "input": data}, str(i["id"])), ("toolEnd", {"ok": i.get("status", "completed") == "completed", "out": result(i)}, str(i["id"]))]
        return out
    return look(cwd, [find("codex"), "app-server"], False, run)


def record(cwd: str, native: str) -> list[Path]:
    """The files that change when something is said in it."""
    return [*(Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions").glob(f"*/*/*/rollout-*-{native}.jsonl")][:1]


def openElsewhere(native: str) -> bool:
    return False  # Codex does not tell
