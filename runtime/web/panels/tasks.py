"""Tasks: `- [ ]` items of plans/ (every day file of the last DAYS days and every later one; done items stay, ticked),
and the board: task notes (tasks/tasks.py) by status, done ones of the last BOARD_DONE_DAYS days.
Writes: add an item to any day's `## Plan` (default today; with doneWhen it becomes a board task due that day),
mark an item done or open again; board: move a task to another status (with the version the page saw; done needs
a proof when the task has doneWhen)."""

import re
from datetime import timedelta

from tasks import tasks as taskNotes
from web.panels.base import PanelError, day, oneLine

NAME = "tasks"
DAYS = 14
BOARD_DONE_DAYS = 14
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
    """{day: rel} of plans/YYYY-MM-DD.md from DAYS ago on (later days too), newest first."""
    since = f"{store.today() - timedelta(days=DAYS):%Y-%m-%d}"
    found = {}
    for rel, path in store.notes("plans"):
        stem = path.stem
        if rel.count("/") == 1 and day(stem) and since <= stem:
            found[stem] = rel
    return dict(sorted(found.items(), reverse=True))


def data(store, query: dict) -> dict:
    """days: today first, then later days (soonest first), then earlier ones (newest first); each with every item,
    done ones too (they stay, ticked). `open`: items not done."""
    today = f"{store.today():%Y-%m-%d}"
    days = {today: {"day": today, "path": f"plans/{today}.md", "items": []}}
    for d, rel in planDays(store).items():
        found = items(store.read(rel))
        if found or d == today:
            days[d] = {"day": d, "path": rel, "items": found}
    for d in days.values():
        d.update(today=d["day"] == today, later=d["day"] > today, open=sum(1 for i in d["items"] if not i["done"]))
    order = [days[today]] + sorted((d for d in days.values() if d["later"]), key=lambda d: d["day"]) \
        + sorted((d for d in days.values() if d["day"] < today), key=lambda d: d["day"], reverse=True)
    return {"today": today, "days": order, "openCount": sum(d["open"] for d in order), "board": board(store)}


def optional(value) -> str:
    if value is None or value == "":
        return ""
    return oneLine(value)


def board(store) -> dict:
    since = f"{store.today() - timedelta(days=BOARD_DONE_DAYS):%Y-%m-%d}"
    found = [t for t in taskNotes.all(store.brain) if not store.hiddenRel(t["path"])
             and (t["status"] in taskNotes.OPEN or (t["done"] or "9999") >= since and t["status"] == "done")]
    for t in found:
        t["late"] = taskNotes.due(t)
    return {"statuses": [s for s in taskNotes.STATUSES if s != "cancelled"], "tasks": found}


def boardCall(store, fn):
    try:
        fn()
    except taskNotes.Changed:
        raise PanelError(409, "changedMeanwhile")
    except taskNotes.TaskError as e:
        raise PanelError(400, "needProof" if "proof" in str(e) else "badInput")
    store.written()
    return data(store, {})


def addTask(store, body: dict) -> dict:
    title, due, doneWhen = oneLine(body.get("title")), body.get("due") or "", optional(body.get("doneWhen"))
    if not title or not isinstance(due, str) or due and day(due) is None:
        raise PanelError(400, "badInput")
    return boardCall(store, lambda: taskNotes.add(store.brain, title, due=due, doneWhen=doneWhen))


def moveTask(store, body: dict) -> dict:
    rel, status, version = body.get("path"), body.get("status"), body.get("hash")
    proof = optional(body.get("proof"))
    if not isinstance(rel, str) or status not in taskNotes.STATUSES or not isinstance(version, str):
        raise PanelError(400, "badInput")
    store.path(rel)  # visible note, else NotAllowed
    return boardCall(store, lambda: taskNotes.move(store.brain, rel, status, version, proof))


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
    """`- [ ] text` into the `## Plan` of body.day (default today). With doneWhen: a board task due that day."""
    entry, when = oneLine(body.get("text")), body.get("day") or f"{store.today():%Y-%m-%d}"
    if day(when) is None:
        raise PanelError(400, "badInput")
    when = f"{day(when):%Y-%m-%d}"
    if optional(body.get("doneWhen")):
        return addTask(store, {"title": entry, "due": when, "doneWhen": body.get("doneWhen")})
    store.update(f"plans/{when}.md", lambda t: addItem(t, entry), LOCK, store.fromTemplate("plans", when))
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


ACTIONS = {"add": add, "setDone": setDone, "addTask": addTask, "moveTask": moveTask}
