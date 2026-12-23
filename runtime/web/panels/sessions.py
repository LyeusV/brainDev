"""Sessions: live session cards (lastSessions/) and the cards already moved to diary/ `## Sessions` (last DAYS days)."""

import re
from datetime import timedelta

from core import names
from core.sections import inCode, section
from memory import cards
from web.panels.base import cut

NAME = "sessions"
DAYS = 14
LIMIT = 40
CARD_CHARS = 4000
ENTRY = re.compile(r"(?m)^### (.+)$")


def live(store) -> list[dict]:
    out = []
    for c in cards.load(store.brain)[:LIMIT]:
        info = c["info"]
        named = cards.nameInfo(c["path"].name) or {}
        text, short = cut(cards.body(c), CARD_CHARS)
        out.append({"date": info["date"], "time": info["time"], "topic": info.get("topic") or "",
                    "agent": named.get("agent", ""), "session": info.get("session") or "",
                    "path": store.rel(c["path"]), "text": text, "truncated": short})
    return out


def diary(store) -> list[dict]:
    since = f"{store.today() - timedelta(days=DAYS):%Y-%m-%d}"
    out = []
    for rel, path in store.notes("diary"):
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
            out.append({"date": when, "heading": m.group(1).strip(), "path": rel, "text": body,
                        "truncated": short})
    out.sort(key=lambda e: (e["date"], e["heading"]), reverse=True)
    return out[:LIMIT]


def data(store, query: dict) -> dict:
    return {"live": live(store), "diary": diary(store), "days": DAYS}


ACTIONS = {}
