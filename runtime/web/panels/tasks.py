"""Tasks: `- [ ]` items of plans/ (every day file of the last DAYS days and every later one; done items stay, ticked),
and the board: task notes (tasks/tasks.py) by status, done ones of the last BOARD_DONE_DAYS days.
Writes: add an item to any day's `## Plan` (default today; with doneWhen it becomes a board task due that day),
mark an item done or open again, edit it (text, done, another day), delete it (the page offers to put it back; the
day file's earlier state is also kept for `brain undo`). Board: move a task to another status, edit it (title, due,
status, project, doneWhen), move its note to trash/ (K17). Every board write carries the version the page saw (a
note changed since is not overwritten); done needs a proof when the task has doneWhen."""

import re
from datetime import timedelta

from core import fsUtil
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
    return {"statuses": [s for s in taskNotes.STATUSES if s != "cancelled"], "tasks": found,
            "projects": taskNotes.projects(store.brain)}


def boardCall(store, fn):
    try:
        fn()
    except taskNotes.Changed:
        raise PanelError(409, "changedMeanwhile")
    except taskNotes.TaskError as e:
        raise PanelError(400, "needProof" if "proof" in str(e) else "badInput")
    except fsUtil.WriteRefused:
        raise PanelError(403, "notAllowed")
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


def addItem(text: str, entry: str, mark: str = " ") -> str:
    """text with `- [ ] entry` (mark x: done) at the end of `## Plan` (replacing the template's empty `- [ ]`)."""
    line = f"- [{mark}] {entry}"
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


def lineAt(lines: list[str], line, text) -> re.Match:
    """The item at line whose text is still text, else 409 (the file changed since the page read it)."""
    m = ITEM.match(lines[line]) if type(line) is int and 0 <= line < len(lines) else None
    if not m or m.group(4) != text:
        raise PanelError(409, "changedMeanwhile")
    return m


def dayRel(store, value, must: bool = True) -> str:
    d = day(value)
    if d is None:
        raise PanelError(400, "badInput")
    rel = f"plans/{d:%Y-%m-%d}.md"
    if must and not store.path(rel).is_file():
        raise PanelError(404, "notFound")
    return rel


def editItem(store, body: dict) -> dict:
    """Change one plan item: newText, done, newDay (moves it to the end of that day's Plan). Checked by its text."""
    rel, line, text = dayRel(store, body.get("day")), body.get("line"), body.get("text")
    if not isinstance(text, str):
        raise PanelError(400, "badInput")
    newText = oneLine(body["newText"]) if body.get("newText") is not None else text
    done = body.get("done")
    if done is not None and not isinstance(done, bool):
        raise PanelError(400, "badInput")
    target = dayRel(store, body["newDay"], must=False) if body.get("newDay") else rel
    moved = {}

    def change(old: str) -> str:
        lines = old.split("\n")
        m = lineAt(lines, line, text)
        mark = ("x" if done else " ") if done is not None else m.group(2)
        if target != rel:
            moved["mark"] = mark
            del lines[line]
            return "\n".join(lines)
        lines[line] = m.group(1) + mark + m.group(3) + newText + lines[line][m.end(4):]
        return "\n".join(lines)

    store.update(rel, change, LOCK)
    if target != rel:
        when = target[len("plans/"):-3]

        store.update(target, lambda t: addItem(t, newText, moved["mark"]), LOCK, store.fromTemplate("plans", when))
    return data(store, {})


def deleteItem(store, body: dict) -> dict:
    """Remove one plan item line; the answer has `removed` (day, line, raw text) so the page can put it back."""
    rel, line, text = dayRel(store, body.get("day")), body.get("line"), body.get("text")
    removed = {}

    def change(old: str) -> str:
        lines = old.split("\n")
        lineAt(lines, line, text)
        removed.update(day=body["day"], line=line, raw=lines[line])
        del lines[line]
        return "\n".join(lines)
    store.update(rel, change, LOCK)
    return {**data(store, {}), "removed": removed}


def restoreItem(store, body: dict) -> dict:
    """Put a deleted item back (the page's Undo): its raw line at its old line, or at the end of the Plan."""
    rel, line, raw = dayRel(store, body.get("day"), must=False), body.get("line"), body.get("raw")
    if not isinstance(raw, str) or not ITEM.match(raw) or "\n" in raw or "\r" in raw or len(raw) > 600 \
            or type(line) is not int:
        raise PanelError(400, "badInput")

    def change(old: str) -> str:
        lines = old.split("\n")
        plan = PLAN.search(old)
        if plan and 0 < line <= len(lines) and old[:plan.start()].count("\n") < line:
            lines.insert(line, raw)
            return "\n".join(lines)
        m = ITEM.match(raw)
        return addItem(old, m.group(4), "x" if m.group(2) != " " else " ")
    store.update(rel, change, LOCK, store.fromTemplate("plans", rel[len("plans/"):-3]))
    return data(store, {})


def editTask(store, body: dict) -> dict:
    """Edit a board task: title, due, doneWhen, status, project, proof (any of them), with the page's version."""
    rel, version = body.get("path"), body.get("hash")
    if not isinstance(rel, str) or not isinstance(version, str):
        raise PanelError(400, "badInput")
    store.path(rel)
    values = {}
    for key in ("title", "due", "doneWhen", "status", "project"):
        if body.get(key) is not None:
            if not isinstance(body[key], str):
                raise PanelError(400, "badInput")
            values[key] = optional(body[key]) if key != "title" else oneLine(body[key])
    if values.get("due") and day(values["due"]) is None:
        raise PanelError(400, "badInput")
    proof = optional(body.get("proof"))
    return boardCall(store, lambda: taskNotes.edit(store.brain, rel, version, proof=proof, **values))


def trashTask(store, body: dict) -> dict:
    """Move a board task's note to trash/ (K17), if it is still the version the page saw."""
    rel, version = body.get("path"), body.get("hash")
    if not isinstance(rel, str) or not isinstance(version, str):
        raise PanelError(400, "badInput")
    path = store.path(rel)
    t = taskNotes.load(store.brain, path) if path.is_file() else None
    if t is None:
        raise PanelError(404, "notFound")
    if t["hash"] != version:
        raise PanelError(409, "changedMeanwhile")
    from trash import trash  # noqa: PLC0415
    try:
        dst = store.trash(rel, taskNotes.LOCK)
    except trash.TrashError as e:
        raise PanelError(403, "cannotTrash" if e.code == "cannotTrash" else "notAllowed")
    return {**data(store, {}), "trashed": dst.removeprefix("trash/")}  # the Trash id: the page offers Undo


ACTIONS = {"add": add, "setDone": setDone, "addTask": addTask, "moveTask": moveTask, "editItem": editItem,
           "deleteItem": deleteItem, "restoreItem": restoreItem, "editTask": editTask, "trashTask": trashTask}
