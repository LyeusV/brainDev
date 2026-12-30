"""Sessions: live session cards (lastSessions/) and those of the last DAYS days that were moved to diary/: a file each; until 0.49
an entry under `## Sessions` of the day's note."""

import re
from datetime import datetime, timedelta

from core import names
from core.sections import inCode, section
from memory import cards
from web.panels.base import cut

NAME = "sessions"
DAYS = 14
LIMIT = 40
CARD_CHARS = 4000
ENTRY = re.compile(r"(?m)^### (.+)$")
HEAD = re.compile(r"\s*(?:(\d{4}-\d{2}-\d{2}) )?(\d{2}:\d{2})(?: ·\s*(.*?)(?:\s*·\s*([0-9A-Fa-f]{8}|-{8}))?)?\s*$")


def shown(store, found: list[dict]) -> list[dict]:
    out = []
    for c in found[:LIMIT]:
        info = c["info"]
        named = cards.nameInfo(c["path"].name) or {}
        text, short = cut(cards.body(c), CARD_CHARS)
        out.append({"date": info["date"], "time": info["time"], "topic": info.get("topic") or "",
                    "agent": named.get("agent", ""), "session": info.get("session") or "",
                    "path": store.rel(c["path"]), "text": text, "truncated": short})
    return out


def live(store) -> list[dict]:
    return shown(store, cards.load(store.brain))


def diary(store) -> list[dict]:
    since = f"{store.today() - timedelta(days=DAYS):%Y-%m-%d}"
    out, files = [], []
    there = {f.name.removeprefix("session-") for f in (store.brain / cards.DIR).glob("*.md")}  # not taken away yet (held open)
    for rel, path in store.notes("diary"):
        if cards.isMoved(rel) and path.name.removeprefix("diary-") not in there and f"{datetime.fromtimestamp(path.stat().st_mtime):%Y-%m-%d}" >= since:  # the name says when it began, it may have gone on for days
            files.append(path)
        when = names.dayOf(path.name, "diary")
        if rel.count("/") != 1 or not when or when < since:
            continue
        text = store.text(path)
        span = section(text, "Sessions")
        if not span:
            continue
        part = text[span[0]:span[1]]
        code = inCode(part)
        heads = [m for m in ENTRY.finditer(part) if not code(m.start())]
        for i, m in enumerate(heads):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(part)
            body, short = cut(part[m.end():end].strip(), CARD_CHARS)
            day, time, topic, session = h.groups() if (h := HEAD.match(m.group(1))) else (None, "", m.group(1), None)
            out.append({"date": day or when, "time": time, "topic": (topic or "").strip(), "agent": "", "session": session or "", "path": rel, "text": body, "truncated": short})
    out += [c for c in shown(store, cards.load(store.brain, files)) if c["date"] >= since]
    out.sort(key=lambda e: (e["date"], e["time"], e["topic"]), reverse=True)
    return out[:LIMIT]


def data(store, query: dict) -> dict:
    return {"live": live(store), "diary": diary(store), "days": DAYS}


ACTIONS = {}
