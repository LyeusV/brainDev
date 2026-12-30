"""Plans: the `- [ ]` items of plans/ (every day file of the last DAYS days and every later one; done items stay,
ticked). Writes: add an item to any day's `## Plan` (default today), mark it done or open again, edit it (text, done,
notes, another day), move all open ones to another day, delete it (to the trash, K17: tasks/planItems.py), make it a task note (promote)."""

import contextlib
import hashlib
import json
import re
from datetime import timedelta

from core import features, fsUtil, names
from core.sections import closed
from tasks import planItems, repeats
from tasks import tasks as taskNotes
from tasks.planItems import addLines
from trash import trash
from web import once
from web.panels.base import PanelError, day, oneLine
from web.panels.tasks import MAX_NOTES, made as madeOf, optional, taskCall
from web.store import NotAllowed

NAME = "plans"
DAYS = 14
OLDEST = 365  # days back an item that was never ticked is still looked for
LOCK = "plans"
ESCAPED = re.compile(r"^(\s*)\\(?=[-*]\s+\[[ xX]\])")


def itemsOf(text: str) -> list[dict]:
    lines, out = text.split("\n"), []  # like the writers below: splitlines() also cuts at U+2028
    for b in planItems.items(text):
        out.append({"line": b.start, "text": b.text, "done": b.done, "notes": notesOf(lines, b)})
    return out


def notesOf(lines: list[str], item) -> str:
    """The lines under an item as the page shows them: not indented, a line that only looks like an item as it was typed."""
    under = planItems.shifted(lines[item.start + 1:item.start + 1 + planItems.noteCount(lines, item)])
    return "\n".join(ESCAPED.sub(r"\1", x.rstrip()) for x in under)


def noteLines(notes: str, lead: str) -> list[str]:
    """An item's notes as lines indented under it (blank lines dropped: other Markdown programs would end the item there)."""
    if not isinstance(notes, str) or len(notes) > MAX_NOTES:
        raise PanelError(400, "tooLong" if isinstance(notes, str) else "badInput")
    notes = closed(notes.replace("\r\n", "\n"))
    out, code = [], planItems.fenced(notes)
    for n, x in enumerate(notes.split("\n")):
        if x.strip():  # a note line that looks like a checkbox item is escaped: it would become an item (not in code)
            out.append(lead + "  " + (planItems.lead(x) + "\\" + x.lstrip() if n not in code and planItems.ITEM.match(x) else x).rstrip())
    return out


def planDays(store) -> dict:
    """{day: rel} of plans/plan-YYYY-MM-DD.md from OLDEST days ago on (later days too), newest first."""
    since = f"{store.today() - timedelta(days=OLDEST):%Y-%m-%d}"
    found = {}
    for rel, path in store.notes("plans"):
        when = names.dayOf(path.name, "plans")
        if rel.count("/") == 1 and when and day(when) and since <= when:
            found[when] = rel
    return dict(sorted(found.items(), reverse=True))


def older(store, days: dict) -> list[dict]:
    """The items of these days that are not done: [{day, path, items}]; a day without one is left out."""
    def look(day: tuple[str, str]) -> dict | None:
        try:
            text = store.read(day[1])
        except (OSError, NotAllowed):  # held by another program, or far too big for a note
            return None
        found = [i for i in itemsOf(text) if not i["done"]] if "[ ]" in text else []
        return {"day": day[0], "path": day[1], "items": found} if found else None
    return [d for d in fsUtil.sideBySide(look, list(days.items())) if d]


def monthOf(store, month: str) -> dict:
    """The days of one month, for the calendar: those before what the page has already."""
    if day(f"{month}-01") is None:
        raise PanelError(400, "badInput")
    out = []
    for path in sorted((store.brain / "plans").glob(f"plan-{month}-*.md")):
        if not (when := names.dayOf(path.name, "plans")) or not day(when):
            continue
        rel = names.dayRel("plans", when)
        try:
            out.append({"day": when, "path": rel, "items": itemsOf(store.read(rel))})
        except (OSError, NotAllowed):
            out.append({"day": when, "path": rel, "items": [], "busy": True})
    return {"month": month, "days": out}


def data(store, query: dict) -> dict:
    """repeats: what comes again (tasks/repeats.py); remind: a notice before an item is possible. ?month=: only monthOf. days: today first, then later days (soonest first), then earlier ones (newest first); each with every item,
    done ones too (they stay, ticked). older: what is not done of the days before those (more than DAYS ago). `open`: items not done; `rest`: moveOpen has something to move; `busy`: cannot be read now."""
    if query.get("month"):
        return monthOf(store, str(query["month"]))
    today = f"{store.today():%Y-%m-%d}"
    days = {today: {"day": today, "path": names.dayRel("plans", today), "items": []}}
    known, since = planDays(store), f"{store.today() - timedelta(days=DAYS):%Y-%m-%d}"
    for d, rel in known.items():
        if d < since:
            continue
        try:
            text = store.read(rel)
        except (OSError, NotAllowed):  # another program holds this one, or it is far too big: the other days still show
            days[d] = {"day": d, "path": rel, "items": [], "busy": True}
            continue
        found = itemsOf(text)
        if found or d == today:
            days[d] = {"day": d, "path": rel, "items": found, "rest": bool(planItems.openParts(text))}
    for d in days.values():
        d.update(today=d["day"] == today, later=d["day"] > today, open=sum(1 for i in d["items"] if not i["done"]))
    order = [days[today]] + sorted((d for d in days.values() if d["later"]), key=lambda d: d["day"]) \
        + sorted((d for d in days.values() if d["day"] < today), key=lambda d: d["day"], reverse=True)
    old = older(store, {d: rel for d, rel in known.items() if d < since})
    return {"today": today, "since": since, "days": order, "older": old, "openCount": sum(d["open"] for d in order) + sum(len(d["items"]) for d in old),
            "projects": taskNotes.projects(store.brain), "repeats": again(store), "remind": features.isOn(store.brain, "notify")}


def again(store) -> list[dict]:
    try:
        return [r.data() for r in repeats.read(store.brain)]
    except OSError:  # held by another program: the plans still show
        return []


def repeatOf(body: dict, was: repeats.Repeat | None = None) -> repeats.Repeat:
    """What the page sends of one that comes again: {key, text, every, day, remind}."""
    key, text, every, first, remind = (body.get(k) for k in ("key", "text", "every", "day", "remind"))
    if not isinstance(key, str) or not repeats.KEY.fullmatch(key) or every not in repeats.EVERY or day(first) is None \
            or remind is not None and (type(remind) is not int or not 0 <= remind <= 366):
        raise PanelError(400, "badInput")
    return repeats.Repeat(key, every, f"{day(first):%Y-%m-%d}", oneLine(text), remind, *((was.skip, was.checked, was.notes) if was else ()))


def addRepeat(store, body: dict) -> dict:
    """Comes again from body.day on; its first day is in the plan at once, also a past one (the user chose it), what is between that and today is past."""
    new = repeatOf(body)
    new.checked = f"{store.today() - timedelta(days=1):%Y-%m-%d}"

    def change(old: str) -> str:
        if len(repeats.parse(old)) >= repeats.MAX:
            raise PanelError(409, "tooMany")
        return repeats.add(old, new)
    store.update(repeats.REL, change, LOCK, repeats.START)
    if new.day <= new.checked:
        rel = names.dayRel("plans", new.day)
        path = store.brain / rel
        if not path.is_file() or not any(b.text == new.text for b in planItems.items(fsUtil.readText(path))):
            put(store, rel, [f"- [ ] {new.text}"])
    return bring(store)


def bring(store) -> dict:
    repeats.bring(store.brain, store.today(), lambda path, change, root, start: fsUtil.rewrite(path, change, root, start, lambda: store.journal([store.rel(path)])))
    return data(store, {})


def editRepeat(store, body: dict) -> dict:
    """Its text, how often, its first day, its notice; days that are in a plan already stay as they are there."""
    new = repeatOf(body)

    def change(r: repeats.Repeat) -> repeats.Repeat:
        same = (r.every, r.day) == (new.every, new.day)
        return repeatOf(body, r if same else repeats.Repeat(r.key, "", "", "", checked=r.checked, notes=r.notes))
    changeRepeat(store, body, change)
    return bring(store)


def changeRepeat(store, body: dict, do) -> None:
    if not isinstance(body.get("key"), str):
        raise PanelError(400, "badInput")

    def change(old: str) -> str:
        if not any(r.key == body["key"] for r in repeats.parse(old)):
            raise PanelError(409, "changedMeanwhile")
        return repeats.change(old, body["key"], do)
    store.update(repeats.REL, change, LOCK, repeats.START)


def skipRepeat(store, body: dict) -> dict:
    """Not on this one day (body.on false: again on it)."""
    if day(body.get("day")) is None:
        raise PanelError(400, "badInput")
    on = f"{day(body['day']):%Y-%m-%d}"

    def change(r: repeats.Repeat) -> repeats.Repeat:
        r.skip = r.skip - {on} if body.get("on") is False else r.skip | {on}
        return r
    changeRepeat(store, body, change)
    return data(store, {})


def deleteRepeat(store, body: dict) -> dict:
    """All days to come; those in a plan already stay. It is in the trash (`trashed`)."""
    out = {"trashed": ""}

    def change(r: repeats.Repeat) -> None:
        out["trashed"] = out["trashed"] or trash.keepText(store.brain, "plans/repeats.item.md", "\n".join(r.lines()) + "\n")
    changeRepeat(store, body, change)
    return {**data(store, {}), **out}


def add(store, body: dict) -> dict:
    """`- [ ] text` into the `## Plan` of body.day (default today), with body.notes under it."""
    entry, when = oneLine(body.get("text")), body.get("day") or f"{store.today():%Y-%m-%d}"
    under, mark = noteLines(body.get("notes") or "", ""), "x" if body.get("done") is True else " "
    if day(when) is None:
        raise PanelError(400, "badInput")
    when = f"{day(when):%Y-%m-%d}"
    if once.before(store, body.get("id")) is None:
        line = put(store, names.dayRel("plans", when), [f"- [{mark}] {entry}", *under])
        once.done(store, body.get("id"), json.dumps({"day": when, "text": entry, "notes": markOf([f"- [{mark}] {entry}", *under]), "line": line, "own": True}))
    return data(store, {})


def setDone(store, body: dict) -> dict:
    if not isinstance(body.get("done"), bool):
        raise PanelError(400, "badInput")
    return editItem(store, {k: body.get(k) for k in ("day", "line", "text", "done", "id", "of", "seen")})


def itemAt(text: str, body: dict):
    """The item with body.text at body.line, or on another line when it is the only one with that text (an item above it
    came or went); its notes must be body.wasNotes, when the page sends what it saw. Else 409: the plan changed. body.seen: the
    notes the page saw, only to tell items with the same text apart: when the one at body.line has other notes now, it is that one
    changed or another one that came there."""
    same, lines = [b for b in planItems.items(text) if b.text == body.get("text")], text.split("\n")
    item = next((b for b in same if b.start == body.get("line")), same[0] if len(same) == 1 else None)
    if len(same) > 1 and isinstance(body.get("seen"), str) and (sure := [b for b in same if notesOf(lines, b) == body["seen"]]) and item not in sure:
        item = sure[0] if body["seen"] and len(sure) == 1 else None
    if item is None or body.get("wasNotes") not in (None, notesOf(lines, item)):
        raise PanelError(409, "changedMeanwhile")
    return item


def dayRel(store, value, must: bool = True) -> str:
    d = day(value)
    if d is None:
        raise PanelError(400, "badInput")
    rel = names.dayRel("plans", f"{d:%Y-%m-%d}")
    if must and not store.path(rel).is_file():
        raise PanelError(404, "notFound")
    return rel


def markOf(new: list[str]) -> str:
    """The notes of an item (its lines, not indented), to see later whether somebody changed them."""
    return markOfNotes(notesOf(new, planItems.items("\n".join(new))[0]))


def markOfNotes(notes: str) -> str:
    return hashlib.sha256(notes.encode("utf-8")).hexdigest()[:16]


def asMade(store, body: dict, sent) -> tuple[dict, dict | None]:
    """(body, what the request `sent` made of the item): the item is meant that this request made (its day and text may be
    other ones than the page knows). body.saw: the notes the page showed (its wasNotes), for sameNotes."""
    try:
        made = json.loads(once.before(store, sent) or "null")
    except ValueError:
        made = None
    return ({**body, "day": made["day"], "text": made["text"], "line": made.get("line", body.get("line")), "wasNotes": None, "seen": None, "saw": body.get("wasNotes")}, made) if made else (body, None)


def sameNotes(lines: list[str], item, body: dict, made: dict | None, again: bool = False) -> None:
    """After asMade: 409 when somebody else changed the notes under the item, and the page did not know. again: the same request
    sent once more; else a change made on the one before it: its notes are what the page showed, or what a change of the page
    itself made of them (own)."""
    now = notesOf(lines, item)
    if made and (again or body.get("saw") is not None and now != body["saw"]) and not ((again or made.get("own")) and markOfNotes(now) == made["notes"]):
        raise PanelError(409, "changedMeanwhile")


def editItem(store, body: dict) -> dict:
    """Change one plan item: newText, done, notes (lines under it), newDay (moves it with all that is under it to the end of
    that day's Plan). id: the same when it is sent again (asMade). of: the id of the change before it, made on the page while
    that one was still on its way."""
    body, made = asMade(store, body, body.get("id"))
    again = made is not None
    if not again:
        body, made = asMade(store, body, body.get("of"))
    rel, text, done, notes = dayRel(store, body.get("day")), body.get("text"), body.get("done"), body.get("notes")
    if not isinstance(text, str) or type(body.get("line")) is not int or done is not None and not isinstance(done, bool):
        raise PanelError(400, "badInput")
    newText = oneLine(body["newText"]) if body.get("newText") is not None else text
    target, out = dayRel(store, body["newDay"], must=False) if body.get("newDay") else rel, {}

    def changed(old: str) -> tuple[list[str], int, list[str], int]:
        """(all lines, where the item's tree begins, its new lines, where it ends)"""
        lines, item = old.split("\n"), itemAt(old, body)
        if made and not again:
            out["own"] = bool(made.get("own")) and markOfNotes(notesOf(lines, item)) == made["notes"]
        if again or notes is not None:
            sameNotes(lines, item, body, made, again)
        m = planItems.ITEM.match(lines[item.start])
        head = m.group(1) + (m.group(2) if done is None else "x" if done else " ") + m.group(3) + newText
        n = item.start + 1 + planItems.noteCount(lines, item)
        under = lines[item.start + 1:n] if notes is None else noteLines(notes, planItems.lead(lines[item.start]))
        return lines, item.start, [head, *under, *lines[n:item.end]], item.end

    def change(old: str) -> str:
        lines, start, new, end = changed(old)
        out["made"] = madeOf(new, start)
        return "\n".join(lines[:start] + new + lines[end:])

    def cut(old: str) -> str:
        """Only what was copied to the other day goes; changed since, it stays here too."""
        lines = old.split("\n")
        same = [b for b in planItems.items(old) if b.text == text and treeMark(lines, b) == there["tree"]]
        for b in sorted(same, key=lambda b: b.start != body["line"])[:1]:
            del lines[b.start:b.end]
        return "\n".join(lines)

    def madeOf(new: list[str], line: int) -> dict:
        return {"day": names.dayOf(target.rpartition("/")[2], "plans"), "text": newText, "notes": markOf(planItems.shifted(new)), "line": line,
                "own": notes is not None or out.get("own", bool(made and made.get("own")))}

    there = half(store, body) if target != rel else None
    if target != rel and there is None:  # write the target first: a failure leaves the item in both days, never in neither
        old = store.read(rel)
        _, _, new, _ = changed(old)
        tree = treeMark(old.split("\n"), itemAt(old, body))
        there = {"tree": tree, "made": madeOf(new, put(store, target, planItems.shifted(new)))}
        halfDone(store, body, there)
    store.update(rel, change if target == rel else cut, LOCK)
    once.done(store, body.get("id"), json.dumps(there["made"] if there else out["made"]))
    if target != rel:
        halfDone(store, body, None)  # both are written: a later change under the same id is a new one
    return data(store, {})


def half(store, body: dict):
    """What an earlier try of this request (body.id) has already put on the other day; it did not come to the second write (the
    file was held, the server stopped). None: nothing yet."""
    made = once.before(store, f"{body['id']}-put") if isinstance(body.get("id"), str) else None
    return json.loads(made) if made else None


def treeMark(lines: list[str], item) -> str:
    """An item with all that is under it, as it stands there."""
    return markOfNotes("\n".join(lines[item.start:item.end]))


def halfDone(store, body: dict, made) -> None:
    if isinstance(body.get("id"), str):
        once.done(store, f"{body['id']}-put", json.dumps(made))


def put(store, rel: str, new: list[str]) -> int:
    """To the end of that day's Plan; the line it begins on."""
    day, at = names.dayOf(rel.rsplit("/", 1)[-1], "plans"), [0]

    def write(old: str) -> str:
        text = addLines(old, new)
        same = next((n for n, (a, b) in enumerate(zip(old.split("\n"), text.split("\n"))) if a != b), old.count("\n") + 1)  # lines above it
        at[0] = next((b.start for b in planItems.items(text) if b.start >= same), 0)
        return text
    store.update(rel, write, LOCK, store.fromTemplate("plans", day))
    return at[0]


def moveOpen(store, body: dict) -> dict:
    """What is still open in body.day's Plan to the end of body.newDay's Plan (what goes and what stays: planItems.openParts).
    The other day is written first; a tree that changed in between stays here too."""
    rel, target, count = dayRel(store, body.get("day")), dayRel(store, body.get("newDay"), must=False), [0]
    if target == rel:
        raise PanelError(400, "badInput")
    sent = half(store, body)
    if sent is None:
        going = [moved for moved, _ in planItems.openParts(store.read(rel))]
        sent = [markOfNotes("\n".join(moved)) for moved in going]
        if going:
            put(store, target, [x for moved in going for x in moved])
            halfDone(store, body, sent)

    def cut(old: str) -> str:
        lines, left = old.split("\n"), list(sent)
        count[0] = 0
        for moved, cuts in reversed(planItems.openParts(old)):
            if (mark := markOfNotes("\n".join(moved))) in left:
                left.remove(mark)
                count[0] += sum(1 for b in planItems.items("\n".join(moved)) if not b.done)
                for a, b in reversed(cuts):
                    del lines[a:b]
        return "\n".join(lines)
    store.update(rel, cut, LOCK)
    return {**data(store, {}), "moved": count[0]}


def promote(store, body: dict) -> dict:
    """Make a plan item a task note (Tasks screen): title, notes, due, status, project, doneWhen; then the item goes from
    the plan (the note is written first: a failure leaves both, never neither). id: sent again, the task that the first request
    made gets what is sent now. itemId: the id of an editItem before it (asMade)."""
    made, (body, item) = once.before(store, body.get("id")), asMade(store, body, body.get("itemId"))
    rel, text, status = dayRel(store, body.get("day")), body.get("text"), body.get("status") or "inbox"
    status = "inbox" if status == "open" else status  # an open day item becomes an inbox task
    if not isinstance(text, str) or status not in taskNotes.STATUSES:
        raise PanelError(400, "badInput")
    if made is None:
        plan = store.read(rel)
        sameNotes(plan.split("\n"), itemAt(plan, body), body, item)  # still there, before anything is written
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
    taken = f"{body.get('id')}-taken"  # the item is gone too: another one with the same text stays
    if made is not None:
        there = taskNotes.load(store.brain, store.path(made)) if store.path(made).is_file() else None
        if there is None:
            raise PanelError(409, "changedMeanwhile")
        taskCall(lambda: out.update(taskNotes.edit(store.brain, made, there["hash"], title=title, due=due, doneWhen=doneWhen,
                                                   status=status, project=project, proof=proof, notes=notes)))
        once.done(store, body.get("id"), out["path"])
        if once.before(store, taken) is None:  # the first request did not come that far
            with contextlib.suppress(PanelError):
                takeItem(store, body, keep=False)
                once.done(store, taken)
        return {**data(store, {}), "task": out["path"], **madeTask(store, out["path"])}

    def make():  # done goes through taskNotes.done: the done date and the proof line, like on the board
        out["path"] = taskNotes.add(store.brain, title, project=project, due=due, doneWhen=doneWhen,
                                    status="inbox" if status == "done" else status, notes=notes)
        if status == "done":
            taskNotes.done(store.brain, out["path"], proof or "")
    taskCall(make)
    once.done(store, body.get("id"), out["path"])
    takeItem(store, body, keep=False)  # it lives on as the task note
    if body.get("id"):
        once.done(store, taken)
    return {**data(store, {}), "task": out.get("path", ""), **madeTask(store, out.get("path"))}


def madeTask(store, rel) -> dict:
    t = taskNotes.load(store.brain, store.path(rel)) if rel else None
    return {"made": madeOf(t)} if t else {}


def takeItem(store, body: dict, keep: bool) -> str:
    """Take one item (with its notes) out of the plan. keep: a copy goes to the trash first; its trash id."""
    rel, out = dayRel(store, body.get("day")), {"id": "", "raw": None}

    def change(old: str) -> str:
        item = itemAt(old, body)
        raw, left = planItems.takeOut(old.split("\n"), item)
        if keep and raw != out["raw"]:
            out["raw"] = raw
            out["id"] = trash.keepText(store.brain, planItems.trashRel(f"{day(body['day']):%Y-%m-%d}", item.start), planItems.deleted(old, item, raw))
        return "\n".join(left)
    store.update(rel, change, LOCK)
    return out["id"]


def deleteItem(store, body: dict) -> dict:
    """Move one plan item to the trash; the answer has its Trash id (`trashed`): the page offers Undo. of: as in editItem."""
    body, made = asMade(store, body, body.get("of"))
    if made:
        text = store.read(dayRel(store, body.get("day")))
        sameNotes(text.split("\n"), itemAt(text, body), body, made)
    trashed = takeItem(store, body, keep=True)
    return {**data(store, {}), "trashed": trashed}


ACTIONS = {"add": add, "setDone": setDone, "editItem": editItem, "moveOpen": moveOpen, "promote": promote, "deleteItem": deleteItem, "addRepeat": addRepeat, "editRepeat": editRepeat,
           "skipRepeat": skipRepeat, "deleteRepeat": deleteRepeat}
