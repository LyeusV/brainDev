"""Tasks: `- [ ]` items of plans/ (today's file whole, open items of the last DAYS days).
Writes: add an item to today's `## Plan`, mark an item done or open again."""

import re
from datetime import timedelta

from web.panels.base import PanelError, day, oneLine

NAME = "tasks"
DAYS = 14
LOCK = "plans"
ITEM = re.compile(r"^(\s*[-*]\s+\[)([ xX])(\]\s*)(.*?)\s*$")
PLAN = re.compile(r"(?m)^##\s+Plan\s*$")


def items(text: str) -> list[dict]:
    out = []
    for n, line in enumerate(text.splitlines()):
        m = ITEM.match(line)
        if m and m.group(4):  # `- [ ]` alone: the template's empty line
            out.append({"line": n, "text": m.group(4), "done": m.group(2) != " "})
    return out


def planDays(store) -> dict:
    """{day: rel} of plans/YYYY-MM-DD.md in the window, newest first."""
    today = store.today()
    since = f"{today - timedelta(days=DAYS):%Y-%m-%d}"
    found = {}
    for rel, path in store.notes("plans"):
        stem = path.stem
        if rel.count("/") == 1 and day(stem) and since <= stem <= f"{today:%Y-%m-%d}":
            found[stem] = rel
    return dict(sorted(found.items(), reverse=True))


def data(store, query: dict) -> dict:
    today = f"{store.today():%Y-%m-%d}"
    days = []
    for d, rel in planDays(store).items():
        found = items(store.read(rel))
        if d != today:
            found = [i for i in found if not i["done"]]
        if found or d == today:
            days.append({"day": d, "path": rel, "today": d == today, "items": found})
    if not days or days[0]["day"] != today:
        days.insert(0, {"day": today, "path": f"plans/{today}.md", "today": True, "items": []})
    return {"today": today, "days": days, "openCount": sum(1 for d in days for i in d["items"] if not i["done"])}


def addItem(text: str, entry: str) -> str:
    """text with `- [ ] entry` at the end of `## Plan` (replacing the template's empty `- [ ]`)."""
    line = f"- [ ] {entry}"
    lines = text.split("\n")
    m = PLAN.search(text)
    if not m:
        return text.rstrip("\n") + f"\n\n## Plan\n{line}\n"
    start = text[:m.start()].count("\n") + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith("## ")), len(lines))
    for i in range(start, end):
        if re.fullmatch(r"\s*[-*]\s+\[ \]\s*", lines[i]):
            lines[i] = line
            return "\n".join(lines)
    last = max((i for i in range(start, end) if lines[i].strip()), default=start - 1)
    lines.insert(last + 1, line)
    return "\n".join(lines)


def add(store, body: dict) -> dict:
    entry = oneLine(body.get("text"))
    today = f"{store.today():%Y-%m-%d}"
    store.update(f"plans/{today}.md", lambda t: addItem(t, entry), LOCK, store.fromTemplate("plans", today))
    return data(store, {})


def setDone(store, body: dict) -> dict:
    d, line, text, done = day(body.get("day")), body.get("line"), body.get("text"), body.get("done")
    if d is None or type(line) is not int or not isinstance(text, str) or not isinstance(done, bool):
        raise PanelError(400, "badInput")

    def change(old: str) -> str:
        lines = old.split("\n")
        m = ITEM.match(lines[line]) if 0 <= line < len(lines) else None
        if not m or m.group(4) != text:
            raise PanelError(409, "changedMeanwhile")
        lines[line] = m.group(1) + ("x" if done else " ") + m.group(3) + m.group(4) + lines[line][m.end(4):]
        return "\n".join(lines)

    rel = f"plans/{d:%Y-%m-%d}.md"
    if not store.path(rel).is_file():
        raise PanelError(404, "notFound")
    store.update(rel, change, LOCK)
    return data(store, {})


ACTIONS = {"add": add, "setDone": setDone}
