"""Plans: the `- [ ]` items of plans/ (every day file of the last DAYS days and every later one; done items stay,
ticked). Writes: add an item to any day's `## Plan` (default today), mark it done or open again, edit it (text, done,
notes, another day), move all open ones to another day, delete it (to the trash, K17: tasks/planItems.py), make it a task note (promote)."""

import re
from datetime import timedelta

from core import names
from tasks import tasks as taskNotes
from tasks.planItems import ITEM, addItem, noteCount, trashRel
from trash import trash
from web import once
from web.panels.base import PanelError, day, oneLine
from web.panels.tasks import MAX_NOTES, optional, taskCall

NAME = "plans"
DAYS = 14
LOCK = "plans"


def items(text: str) -> list[dict]:
    lines = text.split("\n")  # like the writers below: splitlines() also cuts at U+2028
    out = []
    for n, line in enumerate(lines):
        m = ITEM.match(line)
        if m and m.group(4):  # `- [ ]` alone: the template's empty line
            out.append({"line": n, "text": m.group(4), "done": m.group(2) != " ",
                        "notes": "\n".join(unescape(x.strip()) for x in lines[n + 1:n + 1 + noteCount(lines, n)])})
    return out


def unescape(line: str) -> str:
    return line[1:] if line.startswith("\\") and ITEM.match(line[1:]) else line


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
    return {"today": today, "days": order, "openCount": sum(d["open"] for d in order),
            "projects": taskNotes.projects(store.brain)}


def add(store, body: dict) -> dict:
    """`- [ ] text` into the `## Plan` of body.day (default today)."""
    entry, when = oneLine(body.get("text")), body.get("day") or f"{store.today():%Y-%m-%d}"
    if day(when) is None:
        raise PanelError(400, "badInput")
    when = f"{day(when):%Y-%m-%d}"
    if once.before(store, body.get("id")) is None:
        store.update(names.dayRel("plans", when), lambda t: addItem(t, entry), LOCK, store.fromTemplate("plans", when))
        once.done(store, body.get("id"))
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


def moveOpen(store, body: dict) -> dict:
    """Every open item of body.day (with its notes) to the end of body.newDay's Plan, in the same order."""
    rel, target = dayRel(store, body.get("day")), dayRel(store, body.get("newDay"), must=False)
    if target == rel:
        raise PanelError(400, "badInput")
    moved = 0
    for _ in items(store.read(rel)):
        left = next((i for i in items(store.read(rel)) if not i["done"]), None)
        if left is None:
            break
        editItem(store, {"day": body["day"], "newDay": body["newDay"], "line": left["line"], "text": left["text"]})
        moved += 1
    return {**data(store, {}), "moved": moved}


def promote(store, body: dict) -> dict:
    """Make a plan item a task note (Tasks screen): title, notes, due, status, project, doneWhen; then the item goes from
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
    taskCall(make)
    takeItem(store, body, keep=False)  # it lives on as the task note
    return {**data(store, {}), "task": out.get("path", "")}


def takeItem(store, body: dict, keep: bool) -> str:
    """Take one item (with its notes) out of the plan. keep: a copy goes to the trash first; its trash id."""
    rel, line, text = dayRel(store, body.get("day")), body.get("line"), body.get("text")
    out = {"id": ""}

    def change(old: str) -> str:
        lines = old.split("\n")
        lineAt(lines, line, text)
        n = 1 + noteCount(lines, line)
        if keep and not out["id"]:
            raw = "\n".join(x.rstrip("\r") for x in lines[line:line + n]) + "\n"
            out["id"] = trash.keepText(store.brain, trashRel(f"{day(body['day']):%Y-%m-%d}", line), raw)
        del lines[line:line + n]
        return "\n".join(lines)
    store.update(rel, change, LOCK)
    return out["id"]


def deleteItem(store, body: dict) -> dict:
    """Move one plan item to the trash; the answer has its Trash id (`trashed`): the page offers Undo."""
    trashed = takeItem(store, body, keep=True)
    return {**data(store, {}), "trashed": trashed}


ACTIONS = {"add": add, "setDone": setDone, "editItem": editItem, "moveOpen": moveOpen, "promote": promote, "deleteItem": deleteItem}
