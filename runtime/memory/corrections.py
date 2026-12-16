"""Correction hint: a user correction said only in chat becomes a one-line nudge at the next session start.

  python .brain/hooks/userPrompt.py [--agent claude|codex]   (UserPromptSubmit; reads hook JSON from stdin)

On each prompt (at most MAX_PROMPT characters; harness messages skipped) a narrow cue list (English and Turkish,
Turkish letters folded to ASCII) looks for a likely correction ("no, I said", "yanlis anladin", "from now on" ...).
A hit writes a flag file STATE_DIR/<brain id>-<agent>-<session id>.json = {"time", "count", "session"}: never the
prompt text. The hook prints nothing (no token cost per message).
At the next session start (context/build.py) flags of other sessions are read: one whose rule files (memory/rules.md,
projects/*/rules.md) changed after its last cue was saved and is dropped; the rest give ONE context line and are
cleared. Flags older than MAX_AGE_DAYS are dropped unseen. STATE_DIR is disposable (K6).
Parallel sessions (known limit, no parallel-session check, 9.8): a session started while another is still open
shows and clears that one's flag too; a rule the open session saves later no longer cancels the line.
Narrow on purpose (reference measured: a broad word list flagged 142 of 702 sessions, a narrow one 25).
"""

import argparse
import json
import re
import sys
import time
import unicodedata
from datetime import datetime
from pathlib import Path

from core import fsUtil, hookSafe, paths
from memory import cardReminder

BRAIN = paths.ROOT
STATE_DIR = paths.DATA_DIR / "corrections"
MAX_PROMPT = 500     # a correction is a short typed line; long prompts (pastes, specs) are not checked
MAX_AGE_DAYS = 14    # older flags are dropped without a line
CUES = re.compile(
    r"^\s*(?:no|nope|hayir)\b\s*[,.!]"                              # "No, ..." / "Hayir, ..." at the start,
    r"(?!\s*(?:go ahead|go on|proceed|continue|carry on|keep going|(?:that|it)'?s? (?:is )?fine|all good|thanks"
    r"|thank you|devam|sorun yok|gerek yok|tesekkur|sagol)\b)"         # not a plain answer ("No, go ahead")
    r"|\bi (?:already )?(?:said|told you)\b"
    r"|\bthat'?s (?:wrong|not what i)|\bthat is (?:wrong|not what i)|\bnot what i (?:asked|meant|said|wanted)\b"
    r"|\b(?:don'?t|do not|never) do that\b|\bstop doing\b|\bfrom now on\b|\bi prefer\b|\bi (?:don'?t|do not) want you to\b"
    r"|(?:^|[.!?:;]\s+)(?:please\s+)?(?:always|never)\b(?!\s+mind)|\byou (?:should|must) (?:always|never)\b"
    r"|\byanlis (?:anladin|yaptin|olmus|oldu)\b|\b(?:bu|o) yanlis\b|\b(?:oyle|boyle) degil\b"
    r"|\b(?:bunu|onu|sunu|bunlari|bir daha) yapma\b|\bbundan sonra\b|\basla\b|\bhicbir zaman\b"
    r"|(?:^|[.!?:;]\s+)(?:lutfen\s+)?her zaman\b"
    r"|\b(?:demistim|soylemistim|dedim ya)\b|\bistemiyorum\b|\btercih ederim\b")


def fold(text: str) -> str:
    """Lower case ASCII: Turkish letters and accents folded (I/İ/ı -> i, ş -> s ...), typographic apostrophe -> '."""
    text = text.replace("İ", "i").replace("ı", "i").replace("’", "'").replace("ʼ", "'").lower()
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def isCorrection(prompt) -> bool:
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT:
        return False
    if prompt.lstrip().startswith(cardReminder.SYNTHETIC) or prompt.rstrip().endswith("?"):
        return False  # harness text, not the user; a question ("bundan sonra ne yapalim?") is no correction
    return CUES.search(fold(prompt)) is not None


def flagPath(agent: str, sid: str) -> Path:
    return STATE_DIR / f"{hookSafe.brainId(BRAIN)}-{agent}-{sid or 'unknown'}.json"


def readFlag(path: Path) -> dict | None:
    try:
        data = json.loads(fsUtil.readText(path))
    except (OSError, ValueError, UnicodeDecodeError, RecursionError):
        return None
    ok = isinstance(data, dict) and isinstance(data.get("time"), (int, float)) and not isinstance(data.get("time"), bool)
    return data if ok else None


def record(agent: str, data: dict) -> bool:
    """UserPromptSubmit: count a likely correction of this session (time, count, session8; no text)."""
    if not isCorrection(data.get("prompt")):
        return False
    path = flagPath(agent, cardReminder.sessionId(agent, data))
    old = readFlag(path) or {}
    count = old.get("count") if isinstance(old.get("count"), int) and not isinstance(old.get("count"), bool) else 0
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(path, json.dumps({"time": time.time(), "count": count + 1,
                                         "session": cardReminder.session8(agent, data)}))
    return True


def rulesChanged(brain: Path) -> float:
    """Newest modification time of the rule files (0 if none)."""
    files = [brain / "memory" / "rules.md", *(brain / "projects").glob("*/rules.md")]
    times = []
    for f in files:
        try:
            times.append(f.stat().st_mtime)
        except OSError:
            continue
    return max(times, default=0.0)


def pending(agent: str, data: dict, clear: bool = True, brain: Path | None = None) -> str:
    """Session start: one line for flags of other sessions whose rules did not change since; clear=True removes the
    flags read (shown, saved or too old). Never raises for a bad flag file."""
    brain = brain or BRAIN
    if not STATE_DIR.is_dir():
        return ""
    own = flagPath(agent, cardReminder.sessionId(agent, data)).name if cardReminder.sessionId(agent, data) else None
    rules, now = rulesChanged(brain), time.time()
    hits = []
    for path in STATE_DIR.glob(f"{hookSafe.brainId(brain)}-*.json"):
        if path.name == own:
            continue  # this session's own flag (resumed session): it is not "the last session"
        flag = readFlag(path)
        if flag is not None and rules <= flag["time"] and now - flag["time"] <= MAX_AGE_DAYS * 86400:
            hits.append(flag)
        if clear:
            try:
                path.unlink()
            except OSError:
                pass
    if not hits:
        return ""
    last = max(hits, key=lambda f: f["time"])
    count = sum(f["count"] for f in hits if isinstance(f.get("count"), int) and not isinstance(f.get("count"), bool))
    s8 = last.get("session") if isinstance(last.get("session"), str) and re.fullmatch(r"\w[\w-]{7}", last["session"]) else ""
    when = datetime.fromtimestamp(last["time"]).strftime("%Y-%m-%d %H:%M")
    where = f"{len(hits)} earlier sessions" if len(hits) > 1 else "the last session"
    return (f"correction: {where} ({when}{', ' + s8 if s8 else ''}) had {max(count, 1)} likely user corrections; "
            "no rules file changed since. If one should hold for good (see its card), ask the user once "
            "whether to save it as a rule.")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--agent", default="claude", choices=["claude", "codex", "antigravity"])
    agent = parser.parse_args().agent
    try:
        data = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        data = None
    if isinstance(data, dict):
        record(agent, data)
    try:  # brain sync (optional): live, or last fetch older than 2 min: pull
        from sync import hooks as syncHooks  # noqa: PLC0415
        syncHooks.prompt(paths.ROOT)
    except Exception:  # never break the prompt
        pass
    if agent == "antigravity":
        print("{}")  # Antigravity: the same empty JSON answer as hookSafe
