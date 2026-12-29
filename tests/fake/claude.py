"""Stands for `claude -p --input-format stream-json`: the same lines, no model. What it does is written in the message:
say <words> | tool | use <tool> <command> | env <name> | give <path> | write <file> <words> | empty <file> | ask <command> | question | plan | wait <seconds> | crash | leave (it ends while it asks) | fail, one after the other with ";". It keeps its sessions in
FAKE_CLAUDE like the real one keeps its transcripts, and refuses an id that is used already."""

import json
import os
import queue
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from pathlib import Path

args = sys.argv[1:]
opt = {a: args[i + 1] for i, a in enumerate(args) if a.startswith("--") and i + 1 < len(args)}
home = Path(os.environ["FAKE_CLAUDE"])
sid = opt.get("--resume") or opt.get("--session-id")
kept = home / f"{sid}.txt"
if "--session-id" in opt and kept.exists():
    sys.exit(sys.stderr.write(f"Error: Session ID {sid} is already in use.\n") and 1)


def out(**d):
    sys.stdout.write(json.dumps(d) + "\n")
    sys.stdout.flush()


def give(path, name="giveFile"):
    server = json.loads(Path(opt["--mcp-config"]).read_text("utf-8"))["mcpServers"]["brainChat"]
    said = "".join(json.dumps({"jsonrpc": "2.0", "id": i, "method": m, "params": p}, ensure_ascii=False) + "\n" for i, (m, p) in enumerate(
        (("initialize", {"protocolVersion": "2025-06-18"}), ("tools/list", {}), ("tools/call", {"name": name, "arguments": {"path": path}}))))
    p = subprocess.Popen([server["command"], *server["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    p.stdin.write(said.encode())
    p.stdin.flush()
    got = [json.loads(p.stdout.readline())["result"] for _ in range(3)]
    p.stdin.close()
    p.wait(10)
    return ("" if got[2]["isError"] else "ok ") + got[2]["content"][0]["text"]


def bridge(name, data):
    server = json.loads(Path(opt["--mcp-config"]).read_text("utf-8"))["mcpServers"]["brainChat"]
    p = subprocess.Popen([server["command"], *server["args"]], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def call(i, method, params):
        p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params}, ensure_ascii=False) + "\n").encode())
        p.stdin.flush()
        return json.loads(p.stdout.readline())["result"]
    call(1, "initialize", {"protocolVersion": "2025-06-18"})
    call(2, "tools/list", {})
    answer = json.loads(call(3, "tools/call", {"name": "ask", "arguments": {"tool_name": name, "input": data, "tool_use_id": "t"}})["content"][0]["text"])
    p.stdin.close()
    p.wait(10)
    return answer


def hook(name, data):
    command = json.loads(Path(opt["--settings"]).read_text("utf-8"))["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    r = subprocess.run(command, input=json.dumps({"tool_name": name, "tool_input": data}).encode(), capture_output=True, shell=True)
    return json.loads(r.stdout)["hookSpecificOutput"] if r.stdout.strip() else {"permissionDecision": "pass"}


out(type="system", subtype="hook_response", output="x" * 100_000)  # the hooks of a session start speak before the message is read: a full pipe
first = json.loads(sys.stdin.readline())
if first["type"] == "control_request":  # its MCP servers: not all are there at once
    out(type="control_response", response={"response": {"mcpServers": [], "connectorsPending": True}})
    sys.stdin.readline()
    out(type="control_response", response={"response": {"mcpServers": [{"name": "claude.ai Mail", "status": "connected", "tools": [{"name": "send"}, {"name": "search"}, {"name": "x", "_meta": {}}]},
                                                                       {"name": "Drive", "status": "needs-auth"}]}})
    sys.exit()
message = first["message"]["content"]
inbox: queue.Queue = queue.Queue()


def read():
    for line in sys.stdin:
        inbox.put(json.loads(line))
    inbox.put(None)


threading.Thread(target=read, daemon=True).start()
with open(kept, "a", encoding="utf-8") as f:
    f.write(json.dumps([sys.argv[1:], message[0]["text"], len(message)]) + "\n")
if message[0]["text"] == "early":
    time.sleep(60)
out(type="system", subtype="init", session_id=sid)
out(**{**first, "isReplay": True})
m = str(uuid.uuid4())
out(type="stream_event", event={"type": "message_start", "message": {"id": m}})
result, error = "", False
steps = deque(message[0]["text"].split("\n")[0].split(";"))
n = 0
while steps:
    n += 1
    what, _, rest = steps.popleft().strip().partition(" ")
    if what == "say":
        for piece in rest.split(" "):
            out(type="stream_event", event={"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": piece + " "}})
            time.sleep(0.02)
        result = rest
    elif what == "tool":
        out(type="assistant", message={"id": m, "content": [{"type": "tool_use", "id": f"{m}{n}", "name": "Read", "input": {"file_path": "a.txt"}}]})
        out(type="user", message={"content": [{"type": "tool_result", "tool_use_id": f"{m}{n}", "content": "words"}]})
    elif what == "ask":
        a = bridge("Bash", {"command": rest})
        out(type="stream_event", event={"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": f"[{a['behavior']}:{a.get('message', '')}]"}})
    elif what == "give":
        out(type="stream_event", event={"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": f"[{give(rest)}]"}})
    elif what in ("question", "plan"):
        a = hook("AskUserQuestion", {"questions": [{"question": "Which?", "header": "H", "options": [{"label": "A", "description": ""}, {"label": "B", "description": ""}]}]}) \
            if what == "question" else hook("ExitPlanMode", {"plan": "# Do it"})
        out(type="stream_event", event={"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": json.dumps([a["permissionDecision"], a.get("updatedInput", {}).get("answers")])}})
    elif what == "use":  # use <tool> <command>
        name, _, command = rest.partition(" ")
        out(type="stream_event", event={"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": f"[{hook(name, {'command': command})['permissionDecision']}]"}})
    elif what == "closed":
        said = json.loads(Path(opt["--settings"]).read_text("utf-8")).get("permissions", {}).get("deny", [])
        out(type="stream_event", event={"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": json.dumps(said)}})
    elif what == "env":
        out(type="stream_event", event={"type": "content_block_delta", "index": n, "delta": {"type": "text_delta", "text": os.environ.get(rest, "-")}})
    elif what == "write":
        Path(rest.split(" ", 1)[0]).write_text(rest.split(" ", 1)[1] + "\n", encoding="utf-8")
    elif what == "empty":
        Path(rest).write_bytes(b"")
    elif what == "wait":
        time.sleep(float(rest))
    elif what == "crash":
        sys.exit(sys.stderr.write("it broke\n") and 3)
    elif what == "leave":
        threading.Thread(target=bridge, args=("Bash", {"command": "rm x"}), daemon=True).start()
        time.sleep(1.5)
        sys.stderr.write("it broke\n")
        sys.stderr.flush()
        os._exit(3)
    elif what == "limit":  # limit <when it begins anew, or: text>
        if rest.isdigit():
            out(type="rate_limit_event", rate_limit_info={"status": "rejected", "resetsAt": int(rest), "rateLimitType": "five_hour"})
        result, error = "You've hit your 5-hour limit" + ("" if rest.isdigit() else f" · resets {rest} (Europe/Istanbul)"), True
    elif what == "fail":
        result, error = "no more tokens", True
    while True:  # what was said meanwhile: taken after a step, or, too late for this answer, with an answer of its own
        if not steps:
            out(type="result", subtype="success", is_error=error, result=result)
            result, error = "", False
        try:
            more = inbox.get(block=not steps)
        except queue.Empty:
            break
        if more is None:
            if not steps:
                sys.exit()
            break
        time.sleep(float(os.environ.get("FAKE_LATE", 0)))
        out(**{**more, "isReplay": True})
        steps.extend(more["message"]["content"][0]["text"].split("\n")[0].split(";"))
        break
