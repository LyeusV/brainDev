"""Stands for `codex app-server` and `agy acp` (first argument): the same messages, no model. What it does is written in the message, as in
claude.py: say <words> | tool | ask <command> | wait <seconds> | crash | fail, one after the other with ";". Sessions: files in FAKE_CLAUDE."""

import json
import os
import sys
import threading
import time
import uuid
from pathlib import Path

CODEX = sys.argv[1] == "app-server"
home = Path(os.environ["FAKE_CLAUDE"])
answers, wake, stop, lock = {}, threading.Condition(), threading.Event(), threading.Lock()


def send(d):
    with lock:
        sys.stdout.write(json.dumps(d if CODEX else {"jsonrpc": "2.0", **d}) + "\n")
        sys.stdout.flush()


def ask(method, params):
    ident = str(uuid.uuid4())
    send({"id": ident, "method": method, "params": params})
    with wake:
        while ident not in answers and not stop.is_set():
            wake.wait(0.1)
    return answers.get(ident)


def note(d):
    with lock, open(home / "calls.txt", "a", encoding="utf-8") as f:
        f.write(json.dumps(d) + "\n")


def steps(text, sid):
    """("text", words), ("tool",), ("ask", command) ... done by the caller's functions."""
    for n, step in enumerate(text.split("\n")[0].split(";")):
        what, _, rest = step.strip().partition(" ")
        if stop.is_set():
            return "stopped"
        if what == "say":
            for piece in rest.split(" "):
                words(sid, n, piece + " ")
        elif what == "tool":
            tool(sid, f"t{n}")
        elif what == "ask":
            words(sid, n, f"[{permission(sid, f't{n}', rest)}]")
        elif what == "wait":
            stop.wait(float(rest))
        elif what == "crash":
            sys.stderr.write("it broke\n")
            sys.stderr.flush()
            time.sleep(0.2)
            os._exit(3)
        elif what == "fail":
            return "failed"
    return "stopped" if stop.is_set() else "done"


def words(sid, n, text):
    if CODEX:
        send({"method": "item/agentMessage/delta", "params": {"threadId": sid, "itemId": f"m{n}", "delta": text}})
    else:
        send({"method": "session/update", "params": {"sessionId": sid, "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}}})


def tool(sid, ident):
    if CODEX:
        item = {"type": "commandExecution", "id": ident, "command": "ls"}
        send({"method": "item/started", "params": {"threadId": sid, "item": item}})
        send({"method": "item/completed", "params": {"threadId": sid, "item": {**item, "status": "completed", "aggregatedOutput": "words"}}})
    else:
        send({"method": "session/update", "params": {"update": {"sessionUpdate": "tool_call", "toolCallId": ident, "kind": "execute", "title": "ls", "rawInput": {"c": "ls"}}}})
        send({"method": "session/update", "params": {"update": {"sessionUpdate": "tool_call_update", "toolCallId": ident, "status": "completed", "content": [{"type": "content", "content": {"type": "text", "text": "words"}}]}}})


def permission(sid, ident, command):
    if CODEX:
        a = ask("item/commandExecution/requestApproval", {"threadId": sid, "itemId": ident, "command": command, "cwd": "x"})
        return a and a["result"]["decision"]
    a = ask("session/request_permission", {"sessionId": sid, "toolCall": {"title": command, "kind": "execute"},
                                           "options": [{"optionId": "yes", "name": "Yes", "kind": "allow_once"}, {"optionId": "no", "name": "No", "kind": "reject_once"}]})
    return a and a["result"]["outcome"].get("optionId", "cancelled")


def turn(m, sid, text):
    how = steps(text, sid)
    if CODEX:
        send({"method": "turn/completed", "params": {"threadId": sid, "turn": {"id": "u", "status": {"done": "completed", "failed": "failed"}.get(how, "interrupted"),
                                                                              "error": {"message": "no more tokens"} if how == "failed" else None}}})
    else:
        send({"id": m["id"], "error": {"code": 1, "message": "no more tokens"}} if how == "failed" else {"id": m["id"], "result": {"stopReason": "end_turn" if how == "done" else "cancelled"}})
    stop.clear()


for line in sys.stdin:
    m = json.loads(line)
    method, p = m.get("method"), m.get("params") or {}
    if not method:
        with wake:
            answers[m["id"]] = m
            wake.notify_all()
        continue
    note([method, p])
    if method in ("turn/interrupt", "session/cancel"):
        stop.set()
    elif method in ("turn/start", "session/prompt"):
        if CODEX:
            send({"id": m["id"], "result": {"turn": {"id": "u"}}})
        threading.Thread(target=turn, args=(m, p.get("threadId") or p.get("sessionId"), (p.get("input") or p.get("prompt"))[0]["text"]), daemon=True).start()
        continue
    if "id" not in m:
        continue
    ident = str(uuid.uuid4())
    if method == "session/load":  # the old messages first
        for who, text in (("user", "Fix the lamp"), ("user", "Please"), ("agent", "Do"), ("agent", "ne.")):
            send({"method": "session/update", "params": {"update": {"sessionUpdate": f"{who}_message_chunk", "content": {"type": "text", "text": text}}}})
    send({"id": m["id"], "result": {
        "model/list": {"data": [{"id": "gpt-x", "displayName": "X", "supportedReasoningEfforts": [{"reasoningEffort": "low"}]}, {"id": "old", "hidden": True}]},
        "thread/start": {"thread": {"id": ident}},
        "thread/list": {"data": [{"id": "abc", "preview": "Fix the lamp", "updatedAt": 5}, {"id": "empty"}]},
        "thread/read": {"thread": {"turns": [{"items": [{"type": "userMessage", "content": [{"text": "Fix the lamp"}]}, {"type": "agentMessage", "text": "Done."}]}]}},
        "session/new": {"sessionId": ident, "configOptions": [{"id": "model", "options": [{"value": "gem", "name": "Gem"}]}, {"id": "thought_level", "options": [{"value": "low"}]},
                                                              {"id": "mode", "options": [{"value": "plan", "name": "Plan"}]}]},
        "session/list": {"sessions": [{"sessionId": "abc", "title": "Fix the lamp", "cwd": p.get("cwd"), "updatedAt": "2026-12-28T00:00:00Z"}]},
    }.get(method, {})})
