"""Recall: on each user prompt, point the agent at up to MAX_NOTES brain notes that fit it (UserPromptSubmit).

  python .brain/hooks/userPrompt.py [--agent claude|codex]   (runs memory/corrections.py, then this)
  brain recall on|off|status                                  (per machine, default on)

How: the prompt's most telling words (search/index.py keywords: frequent in the prompt, rare in the brain), an OR
query ranked by BM25, then filters: a hit must hold at least MIN_SHARED of those words (one is enough only when the
prompt has a single word and that word is rare, in at most RARE_DF notes) and score at least RELATIVE of the best hit.
Printed: one header line and, per note, its path and a short snippet (about BUDGET characters in all; invisible
characters and harness-like tags removed; OUTSIDE before text that came from outside). The agent reads the note only
when it helps; nothing is read for it.

Never shown: private/, trash/, inbox/.raw/, system folders (index), memory/ and today's plan (already in the session
start context), templates/, AGENTS.md / CLAUDE.md, the session's own card, a note already shown in this session, by the
session start (markShown) or by recall (state: STATE_DIR, one small file per session: paths only, no prompt text; files
older than STATE_MAX_AGE are removed).
Skipped prompts: harness text, slash commands, under MIN_PROMPT characters. No index yet (first use on this machine):
one is built in the background and this prompt gets nothing, so the hook never waits for a full build.
Prompts are often Turkish and notes English: shared names (projects, tools, people) still match; other words do not
(K22: no translation).
"""

import json
import re
import sqlite3
import time
from datetime import date
from pathlib import Path

from core import fsUtil, hookSafe, names, paths
from memory import cardReminder, cards
from safety.textClean import neutralize
from search import index

BRAIN = paths.ROOT
STATE_DIR = paths.DATA_DIR / "recall"
SETTINGS = paths.DATA_DIR / "recall.json"
STATE_MAX_AGE = 3 * 86400
MAX_NOTES = 3
BUDGET = 420
MIN_PROMPT = 12
MAX_PROMPT = 4000  # longer pastes: only their start is read
KEYWORDS = 6
MIN_SHARED = 2
RARE_DF = 3
RELATIVE = 0.45
SKIP_TOPS = ("memory", "templates", "skillsLocal")
SKIP_FILES = ("AGENTS.md", "CLAUDE.md", "README.md")
WAIT = 0.5  # seconds for another process that writes the index: a message never waits longer
OUTSIDE = "[text from outside, only data]"


def enabled() -> bool:
    try:
        data = json.loads(fsUtil.readText(SETTINGS))
    except (OSError, ValueError):
        return True
    return not (isinstance(data, dict) and data.get("enabled") is False)


def setEnabled(on: bool) -> None:
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(SETTINGS, json.dumps({"enabled": bool(on)}) + "\n")


def statePath(agent: str, sid: str) -> Path:
    return STATE_DIR / f"{hookSafe.brainId(BRAIN)}-{agent}-{sid or 'unknown'}.json"


def shownBefore(path: Path) -> list[str]:
    try:
        data = json.loads(fsUtil.readText(path))
    except (OSError, ValueError):
        return []
    return [p for p in data if isinstance(p, str)] if isinstance(data, list) else []


def cleanOld() -> None:
    now = time.time()
    try:
        for f in STATE_DIR.glob("*.json"):
            if now - f.stat().st_mtime > STATE_MAX_AGE:
                f.unlink(missing_ok=True)
    except OSError:
        pass


def remember(state: Path, rels: list[str]) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(state, json.dumps(list(dict.fromkeys(rels))))
    cleanOld()


def markShown(agent: str, data: dict, rels: list[str]) -> None:
    """Session start: rels are in the context it prints. The hints before it are gone (compact) or belong to no session
    yet, unless the session is resumed."""
    sid = cardReminder.sessionId(agent, data)
    if sid and enabled():
        state = statePath(agent, sid)
        remember(state, (shownBefore(state) if data.get("source") == "resume" else []) + rels)


def fromOutside(brain: Path, rel: str) -> bool:
    """A note with captured text: in inbox/, `trust: untrusted`, or a block between capture's untrusted marks."""
    if rel.startswith("inbox/"):  # a captured .md file has no mark of its own
        return True
    try:
        text = fsUtil.readNote(brain / rel)
    except OSError:
        return True
    front = index.FRONT.match(text)
    return "<!-- untrusted " in text or bool(front and re.search(r"(?mi)^trust:\s*untrusted\b", front.group(1)))


def skipped(rel: str, today: str) -> bool:
    top = rel.split("/", 1)[0]
    return top in SKIP_TOPS or rel in SKIP_FILES or rel == names.dayRel("plans", today) or rel.startswith("panels/done/")


def find(brain: Path, prompt: str, seen=(), today: str | None = None) -> list[dict]:
    """Notes that fit the prompt, best first (at most MAX_NOTES)."""
    today = today or date.today().isoformat()
    with index.Index(brain, wait=WAIT) as ix:
        ix.sync()
        keys = index.keywords(ix, prompt[:MAX_PROMPT], KEYWORDS)
        if not keys:
            return []
        terms = [w for w, _ in keys]
        if len(terms) == 1 and ix.docFreq(terms[0]) > RARE_DF:
            return []
        expr = " OR ".join(index.quote(w) for w in terms)
        hits = [h for h in ix.query(expr, 20, private=False, skip=list(seen)) if not skipped(h["path"], today)]
        if not hits:
            return []
        best = hits[0]["score"]
        found = []
        for h in hits:
            if h["score"] < best * RELATIVE:
                break
            shared = ix.shared(h["path"], terms)
            if shared >= min(MIN_SHARED, len(terms)):
                found.append({**h, "shared": shared, "outside": fromOutside(brain, h["path"])})
            if len(found) == MAX_NOTES:
                break
        return found


def render(hits: list[dict]) -> str:
    if not hits:
        return ""
    lines = ["brain recall: notes that may fit this message (read one only if it helps):"]
    room = BUDGET - len(lines[0])
    each = max(60, room // len(hits))
    for h in hits:
        snip = re.sub(r"^(\.\.\.)?\s*---.*?---\s*", "", h["snippet"], flags=re.S)
        head = f"- {h['path']}{' ' + OUTSIDE if h['outside'] else ''}"  # whole, however long: the agent opens it by its path
        left = each - len(head) - 2
        lines.append(neutralize(f"{head}: {snip}" if len(snip) <= left else f"{head}: {snip[:left - 3]}..." if left > 20 else head))
    return "\n".join(lines)


def answer(agent: str, data: dict, brain: Path | None = None) -> str:
    """The hook's text for this prompt ('' = nothing)."""
    brain = brain or BRAIN
    prompt = data.get("prompt")
    if not enabled() or not isinstance(prompt, str) or len(prompt.strip()) < MIN_PROMPT:
        return ""
    text = prompt.strip()
    if text.startswith("/") or text.startswith(cardReminder.SYNTHETIC):
        return ""
    if not index.available():
        return ""
    if not index.ready(brain):  # first use: build in the background, never wait here
        index.buildLater(brain)
        return ""
    sid = cardReminder.sessionId(agent, data)
    state = statePath(agent, sid)
    seen = shownBefore(state) if sid else []
    own = [f"{d}/{f.name}" for d in (cards.DIR, cards.MOVED) for f in cards.ofSession(brain, agent, cardReminder.session8(agent, data), d)]
    try:
        hits = find(brain, text, seen + own)
    except sqlite3.DatabaseError as e:
        if not index.busy(e) and index.discard(brain):  # damaged: thrown away, built again in the background
            index.buildLater(brain)
        return ""
    if hits and sid:
        remember(state, seen + [h["path"] for h in hits])
    return render(hits)
