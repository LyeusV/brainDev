"""On the computer where an agent runs: which moments are worth a notification. Only when this computer is connected (brain
connect). A turn that is over counts when it took longer than `minutes` (brain notify after <n>, default 2); a question of the
agent always counts. The rest (is the user sitting here?) is decided by sender.py, so the agent waits for nothing.
Antigravity tells no start of a turn: there the time since the last key press stands for it."""

import argparse
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

from core import fsUtil, paths, settings
from devices import connect
from notify import presence, sender

MINUTES = 2
NAMES = {"claude": "Claude", "codex": "Codex", "antigravity": "Antigravity"}
TURN_AGE = 7 * 86400
MARKS = re.compile(r"```.*?(?:```|\Z)|`([^`]*)`|(?:\*\*|~~|^#{1,6}\s+|^\s*[-*+]\s+)()|\[([^\]]*)\]\([^)]*\)", re.S | re.M)


def minutes(brain: Path) -> float:
    found = settings.read(brain).get("notify")
    value = found.get("minutes") if isinstance(found, dict) else None
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else MINUTES


def session(agent: str, data: dict) -> str:
    sid = data.get("conversationId") if agent == "antigravity" else data.get("session_id")
    return re.sub(r"[^A-Za-z0-9_-]", "", str(sid))[:80] if isinstance(sid, (str, int)) else ""


def turnFile(brain: Path, agent: str, data: dict) -> Path | None:
    sid = session(agent, data)
    return sender.home(brain) / "turns" / f"{agent}-{sid}.json" if sid else None


def started(path: Path | None) -> float | None:
    try:
        at = json.loads(fsUtil.readText(path))["at"] if path else None
        return at if isinstance(at, (int, float)) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def begin(brain: Path, agent: str, data: dict) -> None:
    """The user sent a message."""
    path = turnFile(brain, agent, data)
    if not path or not connect.read(brain):
        return
    fsUtil.atomicWrite(path, json.dumps({"at": time.time()}))
    for old in path.parent.glob("*.json"):
        if time.time() - old.stat().st_mtime > TURN_AGE:
            fsUtil.unlink(old)
    sender.start(brain, onlyIfWaiting=True)  # what an earlier turn could not send


def end(brain: Path, agent: str, data: dict) -> None:
    """The agent is done with its turn."""
    if not connect.read(brain) or os.environ.get("BRAIN_AGENT_JOB"):  # a job from the page tells it itself
        return
    now, idle = time.time(), presence.idle()
    if agent == "antigravity":
        if data.get("fullyIdle") is False or data.get("terminationReason") == "USER_CANCELED":
            return
        took = idle if idle is not None else float("inf")
    else:
        path = turnFile(brain, agent, data)
        at = started(path)
        if at is None:
            return
        took = now - at
    if took >= minutes(brain) * 60:
        if agent != "antigravity":
            fsUtil.unlink(path)  # one notice for one message of the user, also when the turn goes on after a hook
        put(brain, agent, data, "done", plain(data.get("last_assistant_message")), idle)


def asks(brain: Path, agent: str, data: dict) -> None:
    if connect.read(brain) and not os.environ.get("BRAIN_AGENT_JOB"):
        tool = data.get("tool_name")
        put(brain, agent, data, "asks", plain(data.get("message")) or (tool if isinstance(tool, str) else ""), presence.idle())


def put(brain: Path, agent: str, data: dict, kind: str, text: str, idle: float | None) -> None:
    now = time.time()
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else (data.get("workspacePaths") or [""])[0] if isinstance(data.get("workspacePaths"), list) else ""
    entry = {"id": str(uuid.uuid4()), "kind": kind, "title": f"{NAMES.get(agent, agent)} · {Path(str(cwd)).name or brain.name}", "text": text[:300],
             "at": int(now), "input": None if idle is None else now - idle, "tty": presence.terminal()}
    fsUtil.atomicWrite(sender.home(brain) / "out" / f"{int(now * 1000)}-{entry['id'][:8]}.json", json.dumps(entry, ensure_ascii=False))
    sender.start(brain)


def plain(text) -> str:
    """The first lines of an answer without Markdown and without code."""
    return " ".join(MARKS.sub(lambda m: "" if m[2] is not None else m[1] or m[3] or " ", text[:4000]).split())[:300] if isinstance(text, str) else ""


def asksMain() -> None:
    from core import features  # noqa: PLC0415
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", default="claude", choices=list(NAMES))
    agent = parser.parse_args().agent
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, RecursionError):
        return
    if isinstance(data, dict):
        features.call(paths.ROOT, "notify", "asks", agent, data)
