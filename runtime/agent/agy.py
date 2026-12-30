"""Antigravity: `agy acp`, the Agent Client Protocol (https://agentclientprotocol.com), one process for each turn; the session goes on with
session/resume. Google's terms allow the unmodified program behind an interface of one's own over this protocol (section 6)."""

import base64
import contextlib
import os
import re
import threading
import time
from pathlib import Path

from agent import give, journal, reset, routines
from agent.job import Failed, Job, find, picture, withFiles
from agent.rpc import Rpc, guarded, look
from core import fsUtil

NAME, NOW = "Antigravity", False
SKIP = {"id": "skip", "name": "Skip all permissions", "danger": True}
CLIENT = {"protocolVersion": 1, "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}, "clientInfo": {"name": "brain", "version": "1"}}


def choices(answer: dict) -> dict:
    """What a session offers, by the name of the choice: model, thought_level, mode."""
    return {c["id"]: [{"id": o["value"], "name": o.get("name") or o["value"]} for o in c.get("options", []) if isinstance(o, dict) and "value" in o]
            for c in answer.get("configOptions") or [] if isinstance(c, dict) and "id" in c}


def current(answer: dict, name: str) -> str:
    c = next((c for c in answer.get("configOptions") or [] if isinstance(c, dict) and c.get("id") == name), {})
    return next((o.get("name") or o["value"] for o in c.get("options", []) if isinstance(o, dict) and "value" in o and o["value"] == c.get("currentValue")), "")


def options(cwd: str) -> dict:
    def run(rpc: Rpc) -> dict:
        rpc.call("initialize", CLIENT, 40)
        return choices(rpc.call("session/new", {"cwd": cwd, "mcpServers": []}, 60))
    found = look(cwd, [find("agy"), "acp"], True, run)
    return {"models": found.get("model", []), "efforts": [x["id"] for x in found.get("thought_level", [])], "modes": [*found.get("mode", []), SKIP]}


def commands(cwd: str) -> list[dict]:
    """What may be written after "/": it tells a moment after a session began."""
    there, found = threading.Event(), []

    def heard(_method: str, p: dict) -> None:
        u = p.get("update") or {}
        if u.get("sessionUpdate") == "available_commands_update":
            found.extend(x for x in u.get("availableCommands") or [] if isinstance(x, dict) and x.get("name"))
            there.set()

    def run(rpc: Rpc) -> None:
        rpc.heard = heard
        rpc.call("initialize", CLIENT, 40)
        rpc.call("session/new", {"cwd": cwd, "mcpServers": []}, 60)
        there.wait(15)
    look(cwd, [find("agy"), "acp"], True, run)
    return [{"name": "/" + x["name"], "about": journal.short(str(x.get("description") or ""), 200)} for x in found]


def run(job: Job) -> None:
    exe = find("agy")
    if not exe:
        raise Failed("agy is not installed here")
    live, tools = threading.Event(), set()

    def heard(method: str, p: dict) -> None:
        u = p.get("update") or {}
        kind = u.get("sessionUpdate")
        if method != "session/update" or not live.is_set():  # before that: the old messages, told again
            return
        if kind in ("agent_message_chunk", "agent_thought_chunk"):
            job.piece("text" if kind == "agent_message_chunk" else "think", f"{len(tools)}:{u.get('messageId', '')}", (u.get("content") or {}).get("text", ""))
        elif kind in ("tool_call", "tool_call_update"):
            ident = u.get("toolCallId", "")
            if ident not in tools:
                tools.add(ident)
                job.tool(ident, u.get("name") or u.get("kind") or "tool", u.get("title", ""), u.get("rawInput"))
            if u.get("status") in ("completed", "failed"):
                job.toolEnd(ident, u["status"] == "completed", said(u))

    def asked(method: str, p: dict) -> dict | None:
        if method != "session/request_permission":
            return None
        call, kinds = p.get("toolCall") or {}, {"allow_once": "allow", "allow_always": "always", "reject_once": "deny", "reject_always": "deny"}
        offered = [o for o in p.get("options", []) if isinstance(o, dict)]
        if (isOurs(call) or job.rule and ruled(job.rule, call)) and (yes := next((o for o in offered if o.get("kind") == "allow_once"), None)):
            return {"outcome": {"outcome": "selected", "optionId": yes["optionId"]}}
        a = job.ask("permission", tool=call.get("name") or call.get("kind") or "", title=journal.cut(call.get("title") or "", 300), text=journal.cut(call.get("rawInput") or ""),
                    options=[{"id": o["optionId"], "name": o.get("name", ""), "kind": kinds.get(o.get("kind"), "allow")} for o in offered])
        if job.rule and (no := next((o for o in offered if o.get("kind") == "reject_once"), None)):
            return {"outcome": {"outcome": "selected", "optionId": no["optionId"]}}
        if a is None or a.get("option") not in [o["optionId"] for o in offered]:
            return {"outcome": {"outcome": "cancelled"}}
        return {"outcome": {"outcome": "selected", "optionId": a["option"]}}

    rpc = Rpc(job.start([exe, "acp", *(["--dangerously-skip-permissions"] if job.mode == SKIP["id"] else [])]), heard, asked, True, job.sound)

    def work(tool: list[str]) -> None:
        stopped = job.stopped.is_set
        rpc.call("initialize", CLIENT, 40)
        where = {"cwd": job.cwd, "mcpServers": [{"name": give.SERVER, "command": tool[0], "args": tool[1:], "env": []}]}
        if job.native:
            try:
                out = rpc.call("session/resume", {"sessionId": job.native, **where}, 60, stopped)
            except Failed:
                out = rpc.call("session/load", {"sessionId": job.native, **where}, 120, stopped)
        else:
            out = rpc.call("session/new", where, 60, stopped)
            job.setNative((out or {}).get("sessionId"))
        now = out if isinstance(out, dict) else {}
        mode = ("accept-edits" if job.rule["writes"] else "default") if job.rule else job.mode if job.mode != SKIP["id"] else ""  # a routine: never the user's own setting
        for ident, value in (("model", job.model), ("thought_level", job.effort), ("mode", mode)):
            if value and not stopped():
                now = {**now, **(rpc.call("session/set_config_option", {"sessionId": job.native, "configId": ident, "value": value}) or {})}
        if stopped():
            return
        job.really(current(now, "model"), current(now, "thought_level"))
        live.set()
        parts = [{"type": "text", "text": withFiles(job.prompt, job.files)}]
        parts += [{"type": "image", "mimeType": picture(f), "data": base64.b64encode(Path(f).read_bytes()).decode()} for f in job.files if picture(f)]
        ident = rpc.begin("session/prompt", {"sessionId": job.native, "prompt": parts})
        out = rpc.wait(ident, None, stopped)
        if out is None:
            rpc.notify("session/cancel", {"sessionId": job.native})
            rpc.wait(ident, 6)
        elif out.get("stopReason") not in ("end_turn", "cancelled"):
            raise Failed(str(out.get("stopReason")))
    with give.tool(job) as tool:
        try:
            guarded(job, lambda: work(tool))
        except Failed as e:
            if re.search(r"(?i)quota (reached|exceeded)|RESOURCE_EXHAUSTED", words := f"{e}\n{job.said()}"):
                left = reset.seconds(words)
                job.limited = int(time.time()) + left if left else 0
            raise


WEB = ("search_web", "read_url_content")


def ruled(rule: dict, call: dict) -> bool:
    """What a routine may use without a question."""
    data = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
    if call.get("name") == "call_mcp_tool":
        return routines.allows(rule, str(data.get("ServerName")), str(data.get("ToolName")))
    return call.get("name") in WEB and routines.WEB in rule["may"]


def servers(cwd: str) -> list[dict]:
    """The names in its settings; which tools they have it does not tell."""
    found = journal.load(Path.home() / ".gemini/config/mcp_config.json", {}).get("mcpServers")
    return [{"name": n, "ok": not (isinstance(s, dict) and s.get("disabled")), "tools": []} for n, s in (found if isinstance(found, dict) else {}).items()]


def isOurs(call: dict) -> bool:
    """The tool for files (give.py): it looks itself at what it gives."""
    data = call.get("rawInput")
    return call.get("name") == "call_mcp_tool" and isinstance(data, dict) and (data.get("ServerName"), data.get("ToolName")) == (give.SERVER, give.TOOL)


def clear() -> None:
    """Antigravity writes down what the tools of a server are, also of the one brain gives it for a turn."""
    folder = Path.home() / ".gemini/antigravity-cli/mcp" / give.SERVER
    for name in (f"{give.TOOL}.json", "instructions.md"):
        with contextlib.suppress(OSError):
            fsUtil.unlink(folder / name)
    with contextlib.suppress(OSError):
        folder.rmdir()  # only when nothing else is in it


def said(u: dict) -> str:
    out = "\n".join((c.get("content") or {}).get("text", "") or "\n".join(x for x in (c.get("path"), c.get("newText")) if x) for c in u.get("content") or [] if isinstance(c, dict))
    return out or journal.cut(u.get("rawOutput") or "")


# ---- sessions of the terminal ----
def past(cwd: str = "", limit: int = 15) -> list[dict]:
    """The newest sessions of this folder, of all folders without one."""
    from datetime import datetime  # noqa: PLC0415

    def run(rpc: Rpc) -> list[dict]:
        rpc.call("initialize", CLIENT, 40)
        return rpc.call("session/list", {"cwd": cwd} if cwd else {}, 40).get("sessions", [])
    out = []
    for x in look(cwd or str(Path.home()), [find("agy"), "acp"], True, run):
        if x.get("title") and (not cwd or os.path.normcase(x.get("cwd") or cwd) == os.path.normcase(cwd)):
            try:
                at = int(datetime.fromisoformat(str(x.get("updatedAt")).replace("Z", "+00:00")).timestamp())
            except ValueError:
                at = 0
            out.append({"native": x["sessionId"], "title": journal.short(x["title"]), "at": at, "cwd": cwd or x.get("cwd") or ""})
    return sorted(out, key=lambda x: -x["at"])[:limit]


def known(cwd: str, native: str) -> dict:
    """What is known of one session: {title, named, model, effort}; which model it has is told when it goes on."""
    title = next((x["title"] for x in past(cwd, 1000) if x["native"] == native), "")
    return {"title": title, "named": bool(title), "model": "", "effort": ""}


def resume(native: str) -> list[str]:
    return [find("agy") or "", "--conversation", native]


def told(cwd: str, native: str) -> list[tuple]:
    """All that was said and done in it: [(user or text, words, ""), (tool, {name, title, input}, id), (toolEnd, {ok, out}, id)]."""
    out, tools = [], set()

    def heard(_method: str, p: dict) -> None:
        u = p.get("update") or {}
        kind = {"user_message_chunk": "user", "agent_message_chunk": "text"}.get(u.get("sessionUpdate"))
        if kind:
            text = (u.get("content") or {}).get("text", "")
            if out and out[-1][0] == kind == "text":  # a message of the user comes whole, an answer in pieces
                out[-1] = (kind, out[-1][1] + text, "")
            else:
                out.append((kind, text, ""))
        elif u.get("sessionUpdate") in ("tool_call", "tool_call_update") and (ident := str(u.get("toolCallId") or "")):
            if ident not in tools:
                tools.add(ident)
                out.append(("tool", {"name": u.get("name") or u.get("kind") or "tool", "title": u.get("title", ""), "input": u.get("rawInput")}, ident))
            if u.get("status") in ("completed", "failed"):
                out.append(("toolEnd", {"ok": u["status"] == "completed", "out": said(u)}, ident))

    def run(rpc: Rpc) -> None:
        rpc.heard = heard
        rpc.call("initialize", CLIENT, 40)
        rpc.call("session/load", {"sessionId": native, "cwd": cwd, "mcpServers": []}, 120)
    look(cwd, [find("agy"), "acp"], True, run)
    return [x for x in out if x[1]]


def record(cwd: str, native: str) -> list[Path]:
    """The files that change when something is said in it."""
    f = Path.home() / ".gemini/antigravity-cli/conversations" / f"{native}.db"
    return [f, f.with_name(f"{f.name}-wal")] if f.exists() else []


def openElsewhere(native: str) -> bool:
    return False  # Antigravity does not tell
