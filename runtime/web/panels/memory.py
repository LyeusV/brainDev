"""Memory: profile, soul, rules, threads, journal: text, size against its limit, and whether session start cuts it."""

from context import build as context
from doctor import doctor
from memory import cards
from web.panels.base import cut

NAME = "memory"
LIMITS = {"profile": doctor.PROFILE_CHARS, "soul": doctor.SOUL_CHARS, "threads": doctor.THREADS_CHARS}


def data(store, query: dict) -> dict:
    sizes: dict = {}
    built = context.build(store.brain, store.now(), session=cards.UNKNOWN_SESSION, report=sizes)
    trimmed = set(context.truncated(built))
    files = []
    for key, heading in doctor.MEMORY.items():
        rel = f"memory/{key}.md"
        path = store.brain / rel
        text = store.text(path) if path.is_file() else ""
        body, short = cut(text)
        files.append({"key": key, "title": heading, "path": rel, "exists": path.is_file(), "text": body,
                      "truncated": short, "chars": len(text), "limit": LIMITS.get(key),
                      "inContext": sizes.get(rel, 0), "trimmed": rel in trimmed})
    return {"files": files, "maxRules": doctor.MAX_RULES, "contextBudget": context.TOTAL_BUDGET}


ACTIONS = {}
