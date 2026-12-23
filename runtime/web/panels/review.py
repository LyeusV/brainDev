"""Review: what waits for the user. Inbox cards, open threads (stale ones marked), notes whose `reviewAt` is due,
active projects not touched for STALE_DAYS days. Read-only."""

import re
from datetime import date

from core.names import cardFiles
from doctor.doctor import threadList
from web.panels.base import day, frontmatter, firstLine, head

NAME = "review"
STALE_DAYS = 14
CAPTURED = re.compile(r"^captured:\s*(\d{4}-\d{2}-\d{2})", re.M)
NEXT = re.compile(r"^(?:[-*]\s+)?\**Next step\**:\s*(.+)$", re.I | re.M)


def mtimeDay(path) -> date | None:
    try:
        return date.fromtimestamp(path.stat().st_mtime)
    except OSError:
        return None


def inbox(store) -> list[dict]:
    today, out, files = store.today(), [], set()
    for rel, path in store.notes("inbox"):
        text = head(path)
        m = CAPTURED.search(text)
        captured = day(m.group(1)) if m else mtimeDay(path)
        if m:
            files.update(rel[:rel.rindex("/") + 1] + x for x in cardFiles(text))
        out.append({"path": rel, "first": firstLine(path),
                    "captured": f"{captured:%Y-%m-%d}" if captured else "",
                    "age": (today - captured).days if captured else None})
    return sorted((i for i in out if i["path"] not in files), key=lambda i: i["captured"])  # a captured .md and its card are one


def threads(store) -> list[dict]:
    text = store.text(store.brain / "memory" / "threads.md")
    today, out = store.today(), []
    nexts = {}
    current = None
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("### "):
            current = s[4:].strip()
        elif current and (m := NEXT.match(s)):
            nexts[current] = m.group(1).strip()
    for topic, status in threadList(text):
        d = day(status)
        out.append({"topic": topic, "status": status, "next": nexts.get(topic, ""),
                    "stale": bool(d and (today - d).days > STALE_DAYS)})
    return out


def due(store) -> list[dict]:
    today, out = store.today(), []
    for rel, path in store.notes():
        fm = frontmatter(head(path))
        d = day(fm.get("reviewat", ""))
        if d and d <= today:
            out.append({"path": rel, "first": firstLine(path), "reviewAt": f"{d:%Y-%m-%d}",
                        "late": (today - d).days})
    return sorted(out, key=lambda i: i["reviewAt"])


def stale(store) -> list[dict]:
    today, out = store.today(), []
    for rel, path in store.notes("projects"):
        fm = frontmatter(head(path))
        if fm.get("status", "").lower() != "active" or fm.get("type", "").lower() == "task":  # its tasks are on the Tasks page
            continue
        changed = mtimeDay(path)
        if changed and (today - changed).days > STALE_DAYS:
            out.append({"path": rel, "first": firstLine(path), "changed": f"{changed:%Y-%m-%d}",
                        "days": (today - changed).days})
    return sorted(out, key=lambda i: -i["days"])


def data(store, query: dict) -> dict:
    return store.checked(NAME, lambda: {"inbox": inbox(store), "threads": threads(store), "due": due(store), "stale": stale(store),
                                        "staleDays": STALE_DAYS})


ACTIONS = {}
