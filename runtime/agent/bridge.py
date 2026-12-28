"""Started by Claude Code, not by brain: carries its questions to the connector and the answers back. Uses nothing of brain, only two folders.

  python -I bridge.py mcp  <folder> <pid of the connector>   an MCP server with one tool, "ask" (--permission-prompt-tool)
  python -I bridge.py hook <folder> <pid of the connector>   a PreToolUse hook for AskUserQuestion and ExitPlanMode

A question: <folder>/<id>.ask.json, its answer <id>.answer.json. The connector is gone: the answer is no."""

import json
import os
import sys
import time
import uuid


def alive(pid: int) -> bool:
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
        return os.getppid() != 1
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    handle = k.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    code = ctypes.c_ulong()
    ok = k.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(handle))
    return bool(ok) and code.value == 259


def ask(folder: str, pid: int, body: dict) -> dict:
    name = os.path.join(folder, str(uuid.uuid4()))
    with open(name + ".tmp", "w", encoding="utf-8") as f:
        json.dump(body, f)
    os.replace(name + ".tmp", name + ".ask.json")
    while True:
        try:
            with open(name + ".answer.json", encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            pass
        if not alive(pid):
            return {"behavior": "deny", "message": "brain's connector ended"}
        time.sleep(0.25)


def mcp(folder: str, pid: int) -> None:
    import threading
    lock = threading.Lock()

    def send(ident, result) -> None:
        with lock:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": ident, "result": result}) + "\n")
            sys.stdout.flush()

    def call(m: dict) -> None:
        send(m["id"], {"content": [{"type": "text", "text": json.dumps(ask(folder, pid, {"via": "tool", **m["params"].get("arguments", {})}))}]})
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if "id" not in m or "method" not in m:
            continue
        if m["method"] == "initialize":
            send(m["id"], {"protocolVersion": m["params"]["protocolVersion"], "capabilities": {"tools": {}}, "serverInfo": {"name": "brain", "version": "1"}})
        elif m["method"] == "tools/list":
            send(m["id"], {"tools": [{"name": "ask", "description": "Asks the user for a permission", "inputSchema": {"type": "object", "additionalProperties": True}}]})
        elif m["method"] == "tools/call":
            threading.Thread(target=call, args=(m,), daemon=True).start()  # several may wait at once
        else:
            send(m["id"], {})


def hook(folder: str, pid: int) -> None:
    data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    out = ask(folder, pid, {"via": "hook", "tool_name": data.get("tool_name"), "input": data.get("tool_input"), "tool_use_id": data.get("tool_use_id")})
    say = {"hookEventName": "PreToolUse", "permissionDecision": out["behavior"]}
    if out["behavior"] == "allow":
        say["updatedInput"] = out.get("updatedInput") or data.get("tool_input")
    else:
        say["permissionDecisionReason"] = out.get("message") or "The user said no."
    sys.stdout.write(json.dumps({"hookSpecificOutput": say}))


if __name__ == "__main__":
    {"mcp": mcp, "hook": hook}[sys.argv[1]](sys.argv[2], int(sys.argv[3]))
