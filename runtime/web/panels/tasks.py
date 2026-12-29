"""Tasks: the task notes (tasks/tasks.py), each its own file, by status; done ones of the last DONE_DAYS days.
Writes: add one, move it to another status, edit it (title, due, status, project, doneWhen, notes), move its note to
trash/ (K17). Every write carries the version the page saw (a note changed since is not overwritten); done needs a
proof when the task has doneWhen. The days' `- [ ]` items are the Plans screen (panels/plans.py)."""

from datetime import timedelta

from core import fsUtil
from tasks import tasks as taskNotes
from web import once
from web.panels.base import PanelError, day, oneLine

NAME = "tasks"
DONE_DAYS = 14
MAX_NOTES = 4000  # characters of a task's or an item's notes


def optional(value) -> str:
    if value is None or isinstance(value, str) and not value.strip():
        return ""
    return oneLine(value)


def data(store, query: dict) -> dict:
    since = f"{store.today() - timedelta(days=DONE_DAYS):%Y-%m-%d}"
    found = [t for t in taskNotes.all(store.brain) if not store.hiddenRel(t["path"])
             and (t["status"] in taskNotes.OPEN or (t["done"] or "9999") >= since and t["status"] == "done")]
    for t in found:
        t["late"] = taskNotes.due(t)
    return {"today": f"{store.today():%Y-%m-%d}", "statuses": [s for s in taskNotes.STATUSES if s != "cancelled"], "tasks": found,
            "openCount": sum(1 for t in found if t["status"] in taskNotes.OPEN), "projects": taskNotes.projects(store.brain)}


def taskCall(fn) -> None:
    """Run a task note change; its refusals as the page's errors."""
    try:
        fn()
    except taskNotes.Changed:
        raise PanelError(409, "changedMeanwhile")
    except taskNotes.TaskError as e:
        raise PanelError(400, "needProof" if "proof" in str(e) else "badInput")
    except fsUtil.WriteRefused:
        raise PanelError(403, "notAllowed")


def boardCall(store, fn) -> dict:
    out = {}
    taskCall(lambda: out.update(fn()))
    return {**data(store, {}), "made": made(out)}


def made(t: dict) -> dict:
    """Where the task is now and in which version: what was changed on it later goes there (web/src/lib/queue.ts)."""
    return {"path": t["path"], "hash": t["hash"]}


def addTask(store, body: dict) -> dict:
    title, due, doneWhen = oneLine(body.get("title")), body.get("due") or "", optional(body.get("doneWhen"))
    if not title or not isinstance(due, str) or due and day(due) is None:
        raise PanelError(400, "badInput")
    project = body.get("project") or ""
    notes = body.get("notes") or ""
    if not isinstance(project, str) or not isinstance(notes, str) or len(notes) > MAX_NOTES:
        raise PanelError(400, "badInput")
    status = body.get("status") or "inbox"
    if status not in taskNotes.OPEN:
        raise PanelError(400, "badInput")
    out = {"rel": once.before(store, body.get("id"))}
    if out["rel"] is None:
        taskCall(lambda: out.update(rel=taskNotes.add(store.brain, title, due=due, doneWhen=doneWhen, notes=notes, project=project, status=status)))
        once.done(store, body.get("id"), out["rel"])
    t = taskNotes.load(store.brain, store.brain / out["rel"]) if out["rel"] else None
    return {**data(store, {}), **({"made": made(t)} if t else {})}


def moveTask(store, body: dict) -> dict:
    rel, status, version = body.get("path"), body.get("status"), body.get("hash")
    proof = optional(body.get("proof"))
    if not isinstance(rel, str) or status not in taskNotes.STATUSES or not isinstance(version, str):
        raise PanelError(400, "badInput")
    rel = store.rel(store.path(rel))  # visible note, else NotAllowed; the checked path from here on
    return boardCall(store, lambda: taskNotes.move(store.brain, rel, status, version, proof))


def editTask(store, body: dict) -> dict:
    """Edit a board task: title, due, doneWhen, status, project, proof (any of them), with the page's version."""
    rel, version = body.get("path"), body.get("hash")
    if not isinstance(rel, str) or not isinstance(version, str):
        raise PanelError(400, "badInput")
    rel = store.rel(store.path(rel))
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
    rel = store.rel(path)

    def check() -> None:
        t = taskNotes.load(store.brain, path) if path.is_file() else None
        if t is None:
            raise PanelError(404, "notFound")
        if t["hash"] != version:
            raise PanelError(409, "changedMeanwhile")
    check()
    from trash import trash  # noqa: PLC0415
    from web.panels.trash import refusal  # noqa: PLC0415
    try:
        dst = store.trash(rel, taskNotes.LOCK, check)
    except trash.TrashError as e:
        raise refusal(e) from None
    return {**data(store, {}), "trashed": dst.removeprefix("trash/")}  # the Trash id: the page offers Undo


ACTIONS = {"addTask": addTask, "moveTask": moveTask, "editTask": editTask, "trashTask": trashTask}
