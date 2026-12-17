"""Recall: on each user prompt, point the agent at up to MAX_NOTES brain notes that fit it (UserPromptSubmit).

  python .brain/hooks/userPrompt.py [--agent claude|codex]   (runs memory/corrections.py, then this)
  brain recall on|off|status                                  (per machine, default on)

How: the prompt's most telling words (search/index.py keywords: frequent in the prompt, rare in the brain), an OR
query ranked by BM25, then filters: a hit must hold at least MIN_SHARED of those words (one is enough only when the
prompt has a single word and that word is rare, in at most RARE_DF notes) and score at least RELATIVE of the best hit.
Printed: one header line and, per note, its path and a short snippet (about BUDGET characters in all; invisible
characters and harness-like tags removed). The agent reads the note only when it helps; nothing is read for it.

Never shown: private/, trash/, inbox/.raw/, system folders (index), memory/ and today's plan (already in the session
start context), templates/, AGENTS.md / CLAUDE.md, a note already shown in this session (state: STATE_DIR, one small
file per session: paths only, no prompt text; files older than STATE_MAX_AGE are removed).
Skipped prompts: harness text, slash commands, under MIN_PROMPT characters. No index yet (first use on this machine):
one is built in the background and this prompt gets nothing, so the hook never waits for a full build.
Prompts are often Turkish and notes English: shared names (projects, tools, people) still match; other words do not
(K22: no translation).
"""

import json
import re
import time
from datetime import date
from pathlib import Path

from core import fsUtil, hookSafe, paths
from memory import cardReminder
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


def skipped(rel: str, today: str) -> bool:
    top = rel.split("/", 1)[0]
    return top in SKIP_TOPS or rel in SKIP_FILES or rel == f"plans/{today}.md"


def find(brain: Path, prompt: str, seen=(), today: str | None = None, ix: index.Index | None = None) -> list[dict]:
    """Notes that fit the prompt, best first (at most MAX_NOTES)."""
    today = today or date.today().isoformat()
    own = ix or index.Index(brain)
    try:
        if ix is None:
            own.sync()
        keys = index.keywords(own, prompt[:MAX_PROMPT], KEYWORDS)
        if not keys:
            return []
        terms = [w for w, _ in keys]
        if len(terms) == 1 and own.docFreq(terms[0]) > RARE_DF:
            return []
        expr = " OR ".join(index.quote(w) for w in terms)
        hits = [h for h in own.query(expr, 20, private=False, skip=list(seen)) if not skipped(h["path"], today)]
        if not hits:
            return []
        best = hits[0]["score"]
        found = []
        for h in hits:
            if h["score"] < best * RELATIVE:
                break
            shared = sum(1 for w in terms if own.con.execute(
                "SELECT count(*) FROM notes WHERE rel=? AND notes MATCH ?", (h["path"], index.quote(w))).fetchone()[0])
            if shared >= min(MIN_SHARED, len(terms)):
                found.append({**h, "shared": shared})
            if len(found) == MAX_NOTES:
                break
        return found
    finally:
        if ix is None:
            own.close()


def render(hits: list[dict]) -> str:
    if not hits:
        return ""
    lines = ["brain recall: notes that may fit this message (read one only if it helps):"]
    room = BUDGET - len(lines[0])
    each = max(60, room // len(hits))
    for h in hits:
        snip = re.sub(r"^(\.\.\.)?\s*---.*?---\s*", "", h["snippet"], flags=re.S)
        line = f"- {h['path']}: {snip}"
        lines.append(neutralize(line[:each - 3] + "..." if len(line) > each else line))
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
    if not index.indexFile(brain).is_file():  # first use: build in the background, never wait here
        import host  # here only: it costs ~25 ms of imports (xml, urllib)
        host.detach([str(paths.RUNTIME / "brain.py"), "search", "--reindex", "--brain", str(brain)])
        return ""
    sid = cardReminder.sessionId(agent, data)
    state = statePath(agent, sid)
    seen = shownBefore(state) if sid else []
    hits = find(brain, text, seen)
    if hits and sid:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        fsUtil.atomicWrite(state, json.dumps(seen + [h["path"] for h in hits]))
        cleanOld()
    return render(hits)
