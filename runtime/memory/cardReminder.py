"""Stop hook: remind the agent once per session to write a session card.

  python .brain/hooks/stop.py [--agent claude|codex|antigravity]   (reads hook JSON from stdin)

"Card written" means this session has its own card in lastSessions/ (`*-<agent>-<session8>.md`, or its session8 in the
heading, memory/cards.py) or already in the diary (the archive moved it); without a usable session id: any card file
changed since the session start (cardWritten).

Claude (default): state comes from the transcript. Blocks only if this session changed files or had
at least MIN_PROMPTS real user prompts (harness messages such as <task-notification>, hook feedback, command
wrappers, compact summaries are not prompts), the assistant wrote at least MIN_WORK_CHARS (text and tool input),
the card is not written, and the reminder is not in the transcript yet (only a hook entry counts: a Read of this
file or a user quoting the reminder does not). Changed files: Write/Edit targets in the transcript; without such an
edit but with a tool call that can write (WRITE_TOOLS: Bash, PowerShell, a subagent, an MCP tool; not Read, Grep ...),
the file walk below over the brain only (a linked project's build output is no note), since the later of the recorded
start and the first entry after a pause of RESUME_GAP (a resumed session). Commands that only read (onlyReads: ls, git
log, brain search ...) are no such tool call: what changed meanwhile is somebody else's. Walk unknown (over WALK_MAX files): a
shell command of the session that writes into the brain by its text (safety/secretScan.writesIntoBrain) decides.

Only plans/, tasks/, inbox/ and diary/ changed (a plan, a todo, a loose idea, the day's diary: they are the record
themselves): no work (AGENTS.md: a session that only made a plan gets no card). trash/, private/, hidden folders (.brain/),
the card file and Claude's own files (CLAUDE_OWN: plan mode, its memory, its scratch folder) never count.

Never twice in a row: stop_hook_active (the turn is already a hook continuation) means quiet. Any hook input
(not an object, wrong types, unreadable transcript or state file) gives "no reminder", never a crash.

Codex / Antigravity: their transcripts are not a stable format, so the SessionStart hook records the session
start (every agent, Claude for the fallback above) in STATE_DIR/<agent>-<sessionId>.json (after the card archive ran), with the session's folder (`cwd`) when it is a
linked project outside the brain. Reminds once if a brain note or a file of that folder changed since then and the
card is not written. Each walk skips hidden folders (.obsidian, .brain), node_modules, virtual envs and build output
(WALK_SKIP) and files whose last write was brain's own (ARCHIVE_LOG: the card archive at another session's start, the
links pass after one); after WALK_MAX files the answer is "unknown", which is no reminder here. A change made by
another program in that time (another session, Obsidian, git pull, sync) still counts. STATE_DIR is disposable (K6): losing it costs at most one extra or missing reminder.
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
EDIT_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
WRITE_TOOLS = {"Bash", "PowerShell", "Agent", "Task"}  # and mcp__*: tools that can write files without Write/Edit
SHELL_TOOLS = {"Bash", "PowerShell"}
RESUME_GAP = 4 * 3600  # seconds between two transcript entries: a resumed session, count changes from there on
MIN_PROMPTS = 8
MIN_WORK_CHARS = 300  # assistant output below this is no real work (a greeting, one short answer)
SYNTHETIC = ("<task-notification", "<system-reminder", "<command-", "<local-command", "<bash-", "<user-prompt-submit-hook",
             "Stop hook feedback", "PreToolUse:", "PostToolUse:", "Caveat:", "[Request interrupted",
             "This session is being continued from a previous conversation")  # harness text in a user entry
SYNTHETIC_FLAGS = ("isMeta", "isCompactSummary", "isVisibleInTranscriptOnly", "isSidechain")
SID_MAX = 100  # a session id longer than this is cut (file name length)
STATE_DIR = paths.DATA_DIR / "sessions"
STATE_MAX_AGE = 7 * 86400
WALK_MAX = 20000  # files looked at per folder on a Stop (a huge folder costs at most this many stats)
WALK_SKIP = {"node_modules", "__pycache__", "venv", "env", "site-packages", "dist", "build", "target", "coverage", "out"}
ARCHIVE_LOG = "archiveWrites.json"  # in STATE_DIR: {path: mtime} of the last writes of the card archive and the links pass
START_SLACK = 2  # seconds: writes right at session start (card archive, file time rounding) are not session work
MARK = "brain: this session did meaningful work"
NO_WORK = {"panels", "plans", "tasks", "inbox", "diary", "trash", "private", cards.DIR}  # top brain folders whose changes alone earn no card
CLAUDE_OWN = re.compile(r"/\.claude/(?:plans|projects)/|/te?mp/claude(?:-\d+)?/(?:[^/]+/)+scratchpad/", re.I)
READS = set("""ls dir cat type head tail less more wc grep egrep fgrep rg pwd cd which where file stat du df tree date echo printf
uniq cut jq diff test true sleep get-content gc get-childitem gci select-string sls measure-object select-object where-object
sort-object format-table format-list out-string test-path resolve-path get-item get-date get-location set-location get-command
write-output write-host""".split())
GIT_READS = {"status", "log", "diff", "show", "blame", "ls-files", "rev-parse", "grep", "shortlog", "describe"}
BRAIN_READS = re.compile(r"(?:(?:\S*[\\/])?(?:python[\d.]*|py)(?:\.exe)?\s+(?:-\S+\s+)*\S*brain\.py|brain(?:\.cmd)?)\s+"
                         r"(?:search|status|links|doctor|task (?:list|show))\b(?!.*--fix)")


def reason(sid8: str = cards.UNKNOWN_SESSION, cardFile: Path | None = None, agent: str = "claude") -> str:
    """Under 300 characters besides the card file path (cardFile: given, e.g. another brain's for doctor --tokenReport)."""
    if cardFile is None:
        cardFile = cards.cardPath(BRAIN, agent, sid8)
    return (f"{MARK} but has no card yet. Write it to {cardFile.as_posix()} "
            f"(`## YYYY-MM-DD HH:mm · topic · {sid8}`, format: AGENTS.md), update memory/threads.md if needed. "
            "If nothing is worth saving or you only made a plan, just stop.")


# ---- Claude: transcript based ----

def promptText(entry: dict) -> str | None:
    """Text of a real user prompt, or None (tool results, harness and hook messages, meta entries)."""
    if entry.get("type") != "user" or any(entry.get(flag) for flag in SYNTHETIC_FLAGS):
        return None
    content = entry.get("message", {}).get("content") if isinstance(entry.get("message"), dict) else None
    if isinstance(content, list):  # a prompt with pasted images; tool results are lists too
        if any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
            return None
        content = "\n".join(c.get("text", "") for c in content
                            if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str))
    if not isinstance(content, str) or not content.strip() or content.lstrip().startswith(SYNTHETIC):
        return None
    return content


def workChars(content) -> int:
    """Characters the assistant produced in one entry: text and tool input."""
    if isinstance(content, str):
        return len(content)
    total = 0
    for c in content if isinstance(content, list) else []:
        if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str):
            total += len(c["text"])
        elif isinstance(c, dict) and c.get("type") == "tool_use":
            total += len(json.dumps(c.get("input"), ensure_ascii=False))
    return total


def epoch(stamp) -> float | None:
    try:
        return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()
    except (AttributeError, TypeError, ValueError, OverflowError, OSError):
        return None


def entryText(entry: dict) -> str:
    content = entry.get("message", {}).get("content") if isinstance(entry.get("message"), dict) else entry.get("content")
    if isinstance(content, list):
        content = "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and isinstance(c.get("text"), str))
    return content if isinstance(content, str) else ""


def isReminder(entry: dict) -> bool:
    """A Stop hook's own entry that carries the reminder: a hook attachment, or the "Stop hook feedback" message."""
    a = entry.get("attachment")
    if isinstance(a, dict) and str(a.get("type", "")).startswith("hook"):
        return MARK in json.dumps(a, ensure_ascii=False)
    if entry.get("type") == "system" and "hook" in str(entry.get("subtype", "")).lower():
        return MARK in json.dumps(entry, ensure_ascii=False)
    text = entryText(entry) if entry.get("type") == "user" else ""
    return text.lstrip().startswith("Stop hook feedback") and MARK in text


def onlyReads(command: str) -> bool:
    """A shell command that changes no file, by its text. Not known: it may."""
    if re.search(r"\$\(|`|<\(", command):
        return False
    plain = re.sub(r""""[^"]*"|'[^']*'""", lambda m: re.sub(r"[\s;|&<>]", "_", m.group()[1:-1]), command)
    plain = re.sub(r"[\d&]?>(?:&\d|\s*(?:/dev/null|\$null)(?!\S))", " ", plain)
    if ">" in plain:
        return False
    for part in filter(str.strip, re.split(r"[;|&\n]", plain)):
        first, *rest = part.split()
        if not (first.lower() in READS or first == "git" and rest and rest[0] in GIT_READS or BRAIN_READS.match(part.strip())
                or first == "find" and not re.search(r"\s-(?:delete|exec|ok|fprint)", part)
                or first == "sed" and "-n" in rest and not re.search(r"\s-\w*i|\s--in-place", part)):
            return False
    return True


def isWork(path, cwd=None, brain: Path | None = None) -> bool:
    """An edited file that counts as session work: outside the brain (a linked project), or in the brain but not the
    card file, not in NO_WORK folders or hidden folders. A missing or odd path counts (unknown: assume work)."""
    brain = (brain or BRAIN).resolve()
    if not isinstance(path, str) or not path:
        return True
    try:
        p = Path(path)
        if not p.is_absolute():
            p = Path(cwd if isinstance(cwd, str) and cwd else brain) / p
        p = p.resolve()
        if CLAUDE_OWN.search(p.as_posix()):
            return False
        rel = p.relative_to(brain)
    except ValueError:
        return True  # outside the brain
    except OSError:
        return True
    if not rel.parts:
        return False
    return rel.parts[0] not in NO_WORK and not any(part.startswith(".") for part in rel.parts[:-1])


def editTargets(content) -> tuple[list, bool, list]:
    """(paths of Write/Edit tool calls, any other tool call that can write, shell command texts) in one entry."""
    targets, other, commands = [], False, []
    for c in content if isinstance(content, list) else []:
        if not isinstance(c, dict) or c.get("type") != "tool_use":
            continue
        name = c.get("name") if isinstance(c.get("name"), str) else ""
        inp = c.get("input") if isinstance(c.get("input"), dict) else {}
        if name in EDIT_TOOLS:
            targets.append(inp.get("file_path", inp.get("notebook_path")))
        elif name in WRITE_TOOLS or name.startswith("mcp__"):
            shell = inp.get("command") if name in SHELL_TOOLS and isinstance(inp.get("command"), str) else None
            other = other or shell is None or not onlyReads(shell)
            if shell is not None:
                commands.append(shell)
    return targets, other, commands


def readSession(transcript: Path) -> dict:
    """start (epoch of the first entry), resumed (epoch of the first entry after a RESUME_GAP pause, else start),
    prompts (real user prompts), edited (paths), reminded, work (assistant chars), tools (a tool call that can
    write), commands (shell command texts)."""
    start, prompts, edited, reminded, work, tools = None, 0, [], False, 0, False
    resumed, last, commands = None, None, []
    with transcript.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                entry = json.loads(line)
            except (json.JSONDecodeError, RecursionError):
                continue
            if not isinstance(entry, dict):
                continue
            reminded = reminded or (MARK in line and isReminder(entry))
            stamp = epoch(entry["timestamp"]) if entry.get("timestamp") else None
            if stamp is not None:
                if start is None:
                    start = resumed = stamp
                elif last is not None and stamp - last > RESUME_GAP:
                    resumed = stamp
                last = stamp
            if promptText(entry) is not None:
                prompts += 1
            elif entry.get("type") == "assistant" and isinstance(entry.get("message"), dict):
                content = entry["message"].get("content")
                work += workChars(content)
                targets, other, shell = editTargets(content)
                edited += targets
                tools = tools or other
                commands += shell
    return {"start": start, "resumed": resumed, "prompts": prompts, "edited": edited, "reminded": reminded,
            "work": work, "tools": tools, "commands": commands}


def cardWritten(sid8: str, start: float, agent: str = "claude", resumed: float | None = None) -> bool:
    """This session's card is in lastSessions/, by file name or heading, or in a diary note changed since start (the
    archive moved it there; resumed: only since then, new work after a long pause wants a card again); without a usable session8, a card file changed since start."""
    try:
        if cards.nameSession(sid8) == cards.UNKNOWN_NAME or agent not in cards.AGENTS:
            return any(f.stat().st_mtime >= start for f in (BRAIN / cards.DIR).glob("*.md"))
        if cards.ofSession(BRAIN, agent, sid8):
            return True
        for c in cards.load(BRAIN):  # a name of the agent's own making
            if c["info"]["session"] == sid8 and (cards.nameInfo(c["path"].name) or {}).get("agent", agent) in (agent, cards.UNKNOWN_NAME):
                return True
        heading = re.compile(rf"(?m)^### .*\u00b7 {re.escape(sid8)}\s*$")
        since = resumed or start
        return any(f.stat().st_mtime >= since and heading.search(fsUtil.readNote(f)) for f in (BRAIN / "diary").glob("*.md"))
    except OSError:
        return False


def shouldRemind(data: dict) -> bool:
    if data.get("stop_hook_active"):
        return False
    path = data.get("transcript_path")
    if not isinstance(path, str) or not path or not Path(path).is_file():
        return False
    try:
        s = readSession(Path(path))
    except OSError:
        return False
    start = s["start"]
    if s["reminded"] or start is None or s["work"] < MIN_WORK_CHARS:
        return False
    if cardWritten(session8("claude", data), start, "claude", s["resumed"]):  # cheap: before any walk
        return False
    if s["prompts"] >= MIN_PROMPTS or any(isWork(p, data.get("cwd")) for p in s["edited"]):
        return True
    if not s["tools"]:
        return False
    state = readState("claude", data)  # Bash, PowerShell, a script: look at the brain's files themselves
    since = state.get("start") if state else None
    since = since if isinstance(since, (int, float)) and not isinstance(since, bool) else start
    changed = brainChangedSince(BRAIN, max(since, s["resumed"]), NO_WORK)
    if changed is None:  # too many files to tell: the command texts decide
        from safety import secretScan
        changed = any(secretScan.writesIntoBrain(c, data.get("cwd"), BRAIN.resolve()) for c in s["commands"])
    return changed


# ---- Codex / Antigravity: state file based ----

def sessionId(agent: str, data: dict) -> str:
    sid = data.get("conversationId") if agent == "antigravity" else data.get("session_id")
    if not isinstance(sid, (str, int)) or isinstance(sid, bool):
        return ""
    return "".join(c for c in str(sid) if c.isascii() and (c.isalnum() or c in "-_"))[:SID_MAX]


def session8(agent: str, data: dict) -> str:
    """First 8 characters of the session id for the card heading; cards.UNKNOWN_SESSION if the client gave none."""
    sid = sessionId(agent, data) or (sessionId(agent, {"session_id": os.environ.get("CLAUDE_CODE_SESSION_ID")})
                                     if agent == "claude" else "")
    return sid[:8] if sid else cards.UNKNOWN_SESSION


def statePath(agent: str, data: dict) -> Path | None:
    sid = sessionId(agent, data)
    return STATE_DIR / f"{agent}-{sid}.json" if sid else None


def cardFile(agent: str, data: dict) -> Path:
    """This session's card file, the same at every start, compact, resume and Stop: the one it has, else named after its
    first start (state file)."""
    start = (readState(agent, data) or {}).get("start")
    when = datetime.fromtimestamp(start) if isinstance(start, (int, float)) and not isinstance(start, bool) else None
    return cards.cardPath(BRAIN, agent, session8(agent, data), when)


def markStart(agent: str, data: dict) -> None:
    """Called by context/build.py at session start. Keeps the first start time of a session."""
    path = statePath(agent, data)
    if path is None:
        return
    if path.exists():
        os.utime(path)  # in use: not one of the old ones below
        return
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for old in STATE_DIR.glob("*.json"):
        try:
            if now - old.stat().st_mtime > STATE_MAX_AGE:
                old.unlink(missing_ok=True)
        except OSError:
            pass  # another session removed or holds it
    state = {"start": now, "reminded": False}
    cwd = data.get("cwd")
    if isinstance(cwd, str) and cwd and Path(cwd).is_dir():
        folder = Path(cwd).resolve()
        if folder != BRAIN.resolve() and BRAIN.resolve() not in folder.parents:
            state["cwd"] = str(folder)  # a linked project: its own files count as work too
    fsUtil.atomicWrite(path, json.dumps(state))


def recordWrites(paths: list) -> None:
    """Called by context/build.py after the card archive: its writes are no session's work (see brainChangedSince)."""
    if not paths:
        return
    log = archiveLog()
    for path in paths:
        try:
            log[str(Path(path).resolve())] = Path(path).stat().st_mtime
        except OSError:
            continue
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(STATE_DIR / ARCHIVE_LOG, json.dumps(log))


def archiveLog() -> dict:
    try:
        log = json.loads(fsUtil.readText(STATE_DIR / ARCHIVE_LOG))
    except (OSError, ValueError, RecursionError):
        return {}
    return {k: v for k, v in log.items() if isinstance(v, (int, float)) and time.time() - v < STATE_MAX_AGE} \
        if isinstance(log, dict) else {}


def brainChangedSince(brain: Path, start: float, skipTop: set | frozenset = frozenset()) -> bool | None:
    """Any file in the folder (not hidden folders or files such as temp files, not the card file, not WALK_SKIP
    folders, not skipTop folders right under it, not a file the card archive wrote last) modified after start.
    None (unknown) after WALK_MAX files."""
    seen, archived = 0, None
    for root, dirs, files in os.walk(brain):
        top = Path(root) == brain
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in WALK_SKIP and not (top and d in skipTop)]
        for name in files:
            seen += 1
            if seen > WALK_MAX:
                return None
            path = Path(root) / name
            try:
                if name.startswith("."):
                    continue
                mtime = path.stat().st_mtime
                if mtime > start + START_SLACK:
                    archived = archiveLog() if archived is None else archived
                    if archived.get(str(path.resolve())) != mtime:
                        return True
            except OSError:
                continue  # removed while walking
    return False


def readState(agent: str, data: dict) -> dict | None:
    path = statePath(agent, data)
    if path is None or not path.is_file():
        return None
    try:
        state = json.loads(fsUtil.readText(path))
    except (OSError, ValueError, RecursionError):
        return None
    return state if isinstance(state, dict) else None


def filesChanged(start: float, cwd=None) -> bool:
    """Codex / Antigravity: a brain note (not NO_WORK folders) or a file of the linked folder cwd changed since start.
    Unknown (a huge folder) counts as no change: at most one missed reminder."""
    if brainChangedSince(BRAIN, start, NO_WORK):
        return True
    return isinstance(cwd, str) and Path(cwd).is_dir() and bool(brainChangedSince(Path(cwd), start))


def shouldRemindState(agent: str, data: dict) -> bool:
    if data.get("stop_hook_active"):  # Codex; Antigravity's continuationActive is unreliable
        return False
    state = readState(agent, data)
    if state is None or state.get("reminded"):
        return False
    start = state.get("start")
    if not isinstance(start, (int, float)) or isinstance(start, bool):
        return False
    if cardWritten(session8(agent, data), start, agent):
        return False
    if not filesChanged(start, state.get("cwd")):
        return False
    fsUtil.atomicWrite(statePath(agent, data), json.dumps({**state, "reminded": True}))
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", default="claude", choices=["claude", "codex", "antigravity"])
    agent = parser.parse_args().agent
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    data = data if isinstance(data, dict) else None  # a list, number or string is no hook input
    try:
        os.utime(statePath(agent, data or {}))  # in use: markStart cleans old ones up
    except (OSError, TypeError):  # none
        pass
    try:  # brain sync (optional): commit this answer's changes locally (the sync service pushes them)
        from sync import hooks as syncHooks  # noqa: PLC0415
        syncHooks.turnEnd(BRAIN)
    except Exception:  # never break the turn
        pass
    remind = data is not None and not os.environ.get("BRAIN_ROUTINE") and (shouldRemind(data) if agent == "claude" else shouldRemindState(agent, data))
    if data is not None:
        from undo import journal  # noqa: PLC0415
        journal.stopped(BRAIN, agent, data, goesOn=remind)  # brain undo: what this turn changed
        if not remind:
            from core import features  # noqa: PLC0415
            features.call(BRAIN, "notify", "turnEnd", agent, data)
    if remind:
        decision = "continue" if agent == "antigravity" else "block"
        print(json.dumps({"decision": decision, "reason": reason(session8(agent, data), cardFile(agent, data))}))
    elif agent == "antigravity":
        print("{}")  # Antigravity: the same empty JSON answer as hookSafe (crash, BRAIN_SKIP)

