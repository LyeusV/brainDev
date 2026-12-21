"""Tasks: `- [ ]` items of plans/ (every day file of the last DAYS days and every later one; done items stay, ticked),
and the board: task notes (tasks/tasks.py) by status, done ones of the last BOARD_DONE_DAYS days.
Writes: add an item to any day's `## Plan` (default today; with doneWhen it becomes a board task due that day),
mark an item done or open again, edit it (text, done, another day), delete it (the page offers to put it back; the
day file's earlier state is also kept for `brain undo`). Board: move a task to another status, edit it (title, due,
status, project, doneWhen), move its note to trash/ (K17). Every board write carries the version the page saw (a
note changed since is not overwritten); done needs a proof when the task has doneWhen."""

import re
from datetime import timedelta

from core import fsUtil, names
from tasks import tasks as taskNotes
from web.panels.base import PanelError, day, oneLine

NAME = "tasks"
DAYS = 14
BOARD_DONE_DAYS = 14
LOCK = "plans"
MAX_NOTES = 4000  # characters of an item's notes
ITEM = re.compile(r"^(\s*[-*]\s+\[)([ xX])(\]\s*)(.*?)\s*$")
PLAN = re.compile(r"(?m)^##\s+Plan\s*$")


def items(text: str) -> list[dict]:
    lines = text.splitlines()
    out = []
    for n, line in enumerate(lines):
        m = ITEM.match(line)
        if m and m.group(4):  # `- [ ]` alone: the template's empty line
            out.append({"line": n, "text": m.group(4), "done": m.group(2) != " ",
                        "notes": "\n".join(unescape(x.strip()) for x in lines[n + 1:n + 1 + noteCount(lines, n)])})
    return out


def unescape(line: str) -> str:
    return line[1:] if line.startswith("\\") and ITEM.match(line[1:]) else line


def noteCount(lines: list[str], line: int) -> int:
    """How many lines under the item at line are its notes: indented deeper and not a checkbox item (list lines are
    notes too)."""
    m = ITEM.match(lines[line])
    depth = len(m.group(1)) - len(m.group(1).lstrip()) if m else 0
    n = 0
    for x in lines[line + 1:]:
        lead = len(x) - len(x.lstrip())
        if not x.strip() or lead <= depth or ITEM.match(x):
            break
        n += 1
    return n


def noteLines(notes: str, lead: str) -> list[str]:
    """An item's notes as lines indented under it (blank lines dropped: they would end the item)."""
    if not isinstance(notes, str) or len(notes) > MAX_NOTES:
        raise PanelError(400, "tooLong" if isinstance(notes, str) else "badInput")
    out = []
    for x in notes.replace("\r\n", "\n").split("\n"):
        x = x.strip()
        if x:  # a note line that looks like a checkbox item is escaped: it would become an item
            out.append(lead + "  " + ("\\" + x if ITEM.match(x) else x))
    return out


def planDays(store) -> dict:
    """{day: rel} of plans/plan-YYYY-MM-DD.md from DAYS ago on (later days too), newest first."""
    since = f"{store.today() - timedelta(days=DAYS):%Y-%m-%d}"
    found = {}
    for rel, path in store.notes("plans"):
        when = names.dayOf(path.name, "plans")
        if rel.count("/") == 1 and when and day(when) and since <= when:
            found[when] = rel
    return dict(sorted(found.items(), reverse=True))


def data(store, query: dict) -> dict:
    """days: today first, then later days (soonest first), then earlier ones (newest first); each with every item,
    done ones too (they stay, ticked). `open`: items not done."""
    today = f"{store.today():%Y-%m-%d}"
    days = {today: {"day": today, "path": names.dayRel("plans", today), "items": []}}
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
    return data(store, {})


def addTask(store, body: dict) -> dict:
    title, due, doneWhen = oneLine(body.get("title")), body.get("due") or "", optional(body.get("doneWhen"))
    if not title or not isinstance(due, str) or due and day(due) is None:
        raise PanelError(400, "badInput")
    notes = body.get("notes") or ""
    if not isinstance(notes, str) or len(notes) > MAX_NOTES:
        raise PanelError(400, "badInput")
    return boardCall(store, lambda: taskNotes.add(store.brain, title, due=due, doneWhen=doneWhen, notes=notes))


def moveTask(store, body: dict) -> dict:
    rel, status, version = body.get("path"), body.get("status"), body.get("hash")
    proof = optional(body.get("proof"))
    if not isinstance(rel, str) or status not in taskNotes.STATUSES or not isinstance(version, str):
        raise PanelError(400, "badInput")
    store.path(rel)  # visible note, else NotAllowed
    return boardCall(store, lambda: taskNotes.move(store.brain, rel, status, version, proof))


def addItem(text: str, entry: str, mark: str = " ", notes: list[str] | None = None) -> str:
    """text with `- [ ] entry` (mark x: done) and its note lines at the end of `## Plan` (replacing the template's
    empty `- [ ]`)."""
    line = "\n".join([f"- [{mark}] {entry}", *(notes or [])])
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
    store.update(names.dayRel("plans", when), lambda t: addItem(t, entry), LOCK, store.fromTemplate("plans", when))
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

    rel = names.dayRel("plans", f"{d:%Y-%m-%d}")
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
    rel = names.dayRel("plans", f"{d:%Y-%m-%d}")
    if must and not store.path(rel).is_file():
        raise PanelError(404, "notFound")
    return rel


def editItem(store, body: dict) -> dict:
    """Change one plan item: newText, done, notes (lines under it), newDay (moves it with its notes to the end of
    that day's Plan). Checked by its text."""
    rel, line, text = dayRel(store, body.get("day")), body.get("line"), body.get("text")
    if not isinstance(text, str):
        raise PanelError(400, "badInput")
    newText = oneLine(body["newText"]) if body.get("newText") is not None else text
    done = body.get("done")
    if done is not None and not isinstance(done, bool):
        raise PanelError(400, "badInput")
    notes = body.get("notes")
    target = dayRel(store, body["newDay"], must=False) if body.get("newDay") else rel
    moved = {}

    def change(old: str) -> str:
        lines = old.split("\n")
        m = lineAt(lines, line, text)
        lead = m.group(1)[:len(m.group(1)) - len(m.group(1).lstrip())]
        count = noteCount(lines, line)
        under = noteLines(notes, lead) if notes is not None else lines[line + 1:line + 1 + count]
        mark = ("x" if done else " ") if done is not None else m.group(2)
        if target != rel:
            if not moved:  # the first pass only reads: the target is written before the item leaves
                moved.update(mark=mark, notes=[x[len(lead):] for x in under])
                return old
            del lines[line:line + 1 + count]
            return "\n".join(lines)
        lines[line:line + 1 + count] = [m.group(1) + mark + m.group(3) + newText + lines[line][m.end(4):], *under]
        return "\n".join(lines)

    store.update(rel, change, LOCK)
    if target != rel:  # write the target first: a failure leaves the item in both days, never in neither
        when = names.dayOf(target.rsplit("/", 1)[-1], "plans")
        store.update(target, lambda t: addItem(t, newText, moved["mark"], moved["notes"]), LOCK,
                     store.fromTemplate("plans", when))
        store.update(rel, change, LOCK)
    return data(store, {})


def promote(store, body: dict) -> dict:
    """Make a plan item a task note (board): title, notes, due, status, project, doneWhen; then the item goes from
    the plan (the note is written first: a failure leaves both, never neither)."""
    rel, line, text = dayRel(store, body.get("day")), body.get("line"), body.get("text")
    status = body.get("status") or "inbox"
    status = "inbox" if status == "open" else status  # an open day item becomes an inbox task
    if not isinstance(text, str) or status not in taskNotes.STATUSES:
        raise PanelError(400, "badInput")
    lineAt(store.read(rel).split("\n"), line, text)  # still there, before anything is written
    title, due, notes = oneLine(body.get("title") or text), body.get("due") or "", body.get("notes") or ""
    if not isinstance(due, str) or due and day(due) is None or not isinstance(notes, str) or len(notes) > MAX_NOTES:
        raise PanelError(400, "badInput")
    project = body.get("project") or ""
    if not isinstance(project, str):
        raise PanelError(400, "badInput")
    doneWhen, proof = optional(body.get("doneWhen")), optional(body.get("proof"))
    if status == "done" and doneWhen and not (proof or "").strip():
        raise PanelError(400, "needProof")
    out = {}

    def make():  # done goes through taskNotes.done: the done date and the proof line, like on the board
        out["path"] = taskNotes.add(store.brain, title, project=project, due=due, doneWhen=doneWhen,
                                    status="inbox" if status == "done" else status, notes=notes)
        if status == "done":
            taskNotes.done(store.brain, out["path"], proof or "")
    boardCall(store, make)
    removed = deleteItem(store, {"day": body.get("day"), "line": line, "text": text})
    return {**removed, "task": out.get("path", "")}


def deleteItem(store, body: dict) -> dict:
    """Remove one plan item line; the answer has `removed` (day, line, raw text) so the page can put it back."""
    rel, line, text = dayRel(store, body.get("day")), body.get("line"), body.get("text")
    removed = {}

    def change(old: str) -> str:
        lines = old.split("\n")
        lineAt(lines, line, text)
        n = 1 + noteCount(lines, line)
        removed.update(day=body["day"], line=line, raw="\n".join(x.rstrip("\r") for x in lines[line:line + n]))
        del lines[line:line + n]
        return "\n".join(lines)
    store.update(rel, change, LOCK)
    return {**data(store, {}), "removed": removed}


def restoreItem(store, body: dict) -> dict:
    """Put a deleted item back (the page's Undo): its raw line at its old line, or at the end of the Plan."""
    rel, line, raw = dayRel(store, body.get("day"), must=False), body.get("line"), body.get("raw")
    if not isinstance(raw, str) or not ITEM.match(raw.split("\n")[0]) or "\r" in raw or len(raw) > MAX_NOTES + 600 \
            or type(line) is not int or any(not x.strip() or not x[:1].isspace() for x in raw.split("\n")[1:]):
        raise PanelError(400, "badInput")

    def change(old: str) -> str:
        lines = old.split("\n")
        plan = PLAN.search(old)
        safe = line >= len(lines) or not lines[line][:1].isspace() or ITEM.match(lines[line])  # never inside notes
        if plan and 0 < line <= len(lines) and old[:plan.start()].count("\n") < line and safe:
            lines.insert(line, raw)
            return "\n".join(lines)
        first, *rest = raw.split("\n")
        m = ITEM.match(first)
        return addItem(old, m.group(4), "x" if m.group(2) != " " else " ", [x.strip() and "  " + x.strip() for x in rest])
    store.update(rel, change, LOCK, store.fromTemplate("plans", names.dayOf(rel.rsplit("/", 1)[-1], "plans")))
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
    if body.get("notes") is not None:
        if not isinstance(body["notes"], str) or len(body["notes"]) > MAX_NOTES:
            raise PanelError(400, "badInput")
        values["notes"] = body["notes"]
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


ACTIONS = {"promote": promote, "add": add, "setDone": setDone, "addTask": addTask, "moveTask": moveTask, "editItem": editItem,
           "deleteItem": deleteItem, "restoreItem": restoreItem, "editTask": editTask, "trashTask": trashTask}
