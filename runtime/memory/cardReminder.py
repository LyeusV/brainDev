"""Stop hook: remind the agent once per session to write a session card.

  python .brain/hooks/stop.py [--agent claude|codex|antigravity]   (reads hook JSON from stdin)

"Card written" means memory/lastSession.md has a card heading ending in this session's session8 (cardWritten);
only without a usable session id the file time is compared with the session start (the card archive and other
sessions also write the file, so its time alone is no proof).

Claude (default): state comes from the transcript. Blocks only if this session changed files or had
at least MIN_PROMPTS prompts, the card is not written, and the reminder is not in the transcript yet.

Codex / Antigravity: their transcripts are not a stable format, so the SessionStart hook records the session
start in STATE_DIR/<sessionId>.json (after the card archive ran). Reminds once if a brain note changed since then
and the card is not written. STATE_DIR is disposable (K6): losing it costs at most one extra or missing reminder.
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from core import fsUtil, paths
from memory import cards

BRAIN = paths.ROOT
CARD_FILE = BRAIN / "memory" / "lastSession.md"
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
MIN_PROMPTS = 8
STATE_DIR = paths.DATA_DIR / "sessions"
STATE_MAX_AGE = 7 * 86400
START_SLACK = 2  # seconds: writes right at session start (card archive, file time rounding) are not session work
MARK = "brain: this session did meaningful work"


def reason(sid8: str = cards.UNKNOWN_SESSION) -> str:
    return (f"{MARK} but the brain's session card file ({CARD_FILE.as_posix()}) has no card for it. "
            f"Add a short card on top (heading `## YYYY-MM-DD HH:mm · topic · {sid8}`, format: AGENTS.md) "
            "and update memory/threads.md there if needed. If nothing is worth saving or you only made a plan, just stop.")


# ---- Claude: transcript based ----

def readSession(transcript: Path) -> tuple[float | None, int, bool, bool]:
    """Return (start time as epoch, user prompt count, any file edits, already reminded)."""
    start, prompts, edited, reminded = None, 0, False, False
    with transcript.open(encoding="utf-8") as f:
        for line in f:
            reminded = reminded or MARK in line
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if start is None and entry.get("timestamp"):
                start = datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            content = (entry.get("message") or {}).get("content")
            if entry.get("type") == "user" and isinstance(content, str) and not entry.get("isMeta"):
                # skip command/system wrappers and hook feedback
                if not content.startswith(("<", "Stop hook feedback")):
                    prompts += 1
            elif entry.get("type") == "assistant" and isinstance(content, list):
                edited = edited or any(c.get("type") == "tool_use" and c.get("name") in EDIT_TOOLS
                                       for c in content if isinstance(c, dict))
    return start, prompts, edited, reminded


def cardWritten(sid8: str, start: float) -> bool:
    """A card of this session is in the card file; without a usable session8, the file changed since start."""
    if not CARD_FILE.is_file():
        return False
    if re.fullmatch(r"[0-9A-Za-z_-]{8}", sid8) and sid8 != cards.UNKNOWN_SESSION:
        pattern = rf"(?m)^##\s+\d{{4}}-\d{{2}}-\d{{2}}\s.*·\s*{re.escape(sid8)}(?:\s*\[keep\])?\s*$"
        return re.search(pattern, fsUtil.readText(CARD_FILE), re.I) is not None
    return CARD_FILE.stat().st_mtime >= start


def shouldRemind(data: dict) -> bool:
    if data.get("stop_hook_active"):
        return False
    transcript = Path(data.get("transcript_path") or "")
    if not transcript.is_file():
        return False
    start, prompts, edited, reminded = readSession(transcript)
    if reminded or start is None or not (edited or prompts >= MIN_PROMPTS):
        return False
    return not cardWritten(session8("claude", data), start)


# ---- Codex / Antigravity: state file based ----

def sessionId(agent: str, data: dict) -> str:
    sid = data.get("conversationId") if agent == "antigravity" else data.get("session_id")
    return "".join(c for c in str(sid or "") if c.isalnum() or c in "-_")


def session8(agent: str, data: dict) -> str:
    """First 8 characters of the session id for the card heading; cards.UNKNOWN_SESSION if the client gave none."""
    sid = sessionId(agent, data) or (sessionId(agent, {"session_id": os.environ.get("CLAUDE_CODE_SESSION_ID")})
                                     if agent == "claude" else "")
    return sid[:8] if sid else cards.UNKNOWN_SESSION


def statePath(agent: str, data: dict) -> Path | None:
    sid = sessionId(agent, data)
    return STATE_DIR / f"{agent}-{sid}.json" if sid else None


def markStart(agent: str, data: dict) -> None:
    """Called by context/build.py at session start. Keeps the first start time of a session."""
    path = statePath(agent, data)
    if path is None or path.exists():
        return
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in STATE_DIR.glob("*.json"):
        if now - old.stat().st_mtime > STATE_MAX_AGE:
            old.unlink(missing_ok=True)
    fsUtil.atomicWrite(path, json.dumps({"start": now, "reminded": False}))


def brainChangedSince(brain: Path, start: float) -> bool:
    """Any note in the brain (not hidden folders or files such as temp files, not the card file) modified after start."""
    for root, dirs, files in os.walk(brain):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            path = Path(root) / name
            if not name.startswith(".") and path != CARD_FILE and path.stat().st_mtime > start + START_SLACK:
                return True
    return False


def shouldRemindState(agent: str, data: dict) -> bool:
    if data.get("stop_hook_active"):  # Codex; Antigravity's continuationActive is unreliable
        return False
    path = statePath(agent, data)
    if path is None or not path.is_file():
        return False
    state = json.loads(fsUtil.readText(path))
    if state.get("reminded"):
        return False
    start = state["start"]
    if cardWritten(session8(agent, data), start):
        return False
    if not brainChangedSince(BRAIN, start):
        return False
    fsUtil.atomicWrite(path, json.dumps({**state, "reminded": True}))
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", default="claude", choices=["claude", "codex", "antigravity"])
    agent = parser.parse_args().agent
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        data = None
    remind = data is not None and (shouldRemind(data) if agent == "claude" else shouldRemindState(agent, data))
    if remind:
        decision = "continue" if agent == "antigravity" else "block"
        print(json.dumps({"decision": decision, "reason": reason(session8(agent, data))}))
    elif agent == "antigravity":
        print("{}")  # Antigravity: the same empty JSON answer as hookSafe (crash, BRAIN_SKIP)

