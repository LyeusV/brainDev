"""Notes: the folder tree, one note (text + version hash), save with a version check, new note, move to trash.

A save sends the hash of the version the page opened; if the file changed since (an agent, the other machine
through sync), 409 changedMeanwhile with the current text, and nothing is overwritten. Delete = brain trash (K17).
"""

import hashlib

from core import lock, names, settings
from web import once
from web.panels.base import PanelError, firstLine
from web.store import NotAllowed

NAME = "notes"
LOCK = "notes"
MAX_NOTE = 1_000_000  # characters of a note saved from the page
PINNED, MOST = "pinnedNotes", 50  # settings.json: paths, the last pinned first


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def tree(store) -> dict:
    """{folders: [rel], notes: [{path, folder, name, modified, private}]}: every visible note, and every visible
    folder (empty ones too, so a new brain shows its folders and a note can be made in any of them)."""
    notes, folders = [], set(store.folders())
    for rel, path in store.notes():
        folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
        parts = folder.split("/") if folder else []
        folders.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
        try:
            st = path.stat()
        except OSError:  # moved or deleted just now
            continue
        known = store.previews.get(rel)
        if not known or known[:2] != (st.st_mtime_ns, st.st_size):
            known = store.previews[rel] = (st.st_mtime_ns, st.st_size, firstLine(path))
        notes.append({"path": rel, "folder": folder, "name": path.stem, "title": path.stem,
                      "preview": known[2], "modified": st.st_mtime, "private": store.isPrivate(rel)})
    return {"folders": sorted(folders), "notes": notes, "pinned": pinned(store, [n["path"] for n in notes])}


def pinned(store, paths: list[str]) -> list[str]:
    """The pinned notes that are there. One that was moved is known by its name, when only one note has it."""
    said, there, out = settings.read(store.brain).get(PINNED), set(paths), []
    for rel in said if isinstance(said, list) else []:
        if isinstance(rel, str) and rel not in there:
            same = [p for p in paths if p.rsplit("/", 1)[-1] == rel.rsplit("/", 1)[-1]]
            rel = same[0] if len(same) == 1 else None
        if isinstance(rel, str) and rel not in out:
            out.append(rel)
    return out[:MOST]


def pin(store, body: dict) -> dict:
    """{path, on}"""
    rel, now = body.get("path"), tree(store)
    if not isinstance(rel, str) or not isinstance(body.get("on"), bool):
        raise PanelError(400, "badInput")
    left = [p for p in now["pinned"] if p != rel]
    if body["on"]:
        if rel not in {n["path"] for n in now["notes"]}:
            raise PanelError(404, "notFound")
        if len(left) >= MOST:
            raise PanelError(400, "tooMany")
        left = [rel, *left]
    if left != now["pinned"] or not body["on"]:
        try:
            settings.put(store.brain, PINNED, left or None)
        except settings.SettingsError:
            raise PanelError(409, "badSettings") from None
    return {**now, "pinned": left}


def note(store, rel: str) -> dict:
    try:
        text = store.read(rel)
        modified = store.path(rel).stat().st_mtime
    except NotAllowed as e:
        missing = str(e) == "missing"
        raise PanelError(404 if missing else 403, "notFound" if missing else "notAllowed")
    return {"path": rel, "title": rel.rsplit("/", 1)[-1][:-3], "text": text.replace("\r\n", "\n"), "hash": digest(text), "modified": modified,
            "private": store.isPrivate(rel)}


def data(store, query: dict) -> dict:
    return note(store, query["path"]) if query.get("path") else tree(store)


def text(body: dict, key: str = "text") -> str:
    value = body.get(key)
    if not isinstance(value, str):
        raise PanelError(400, "badInput")
    if len(value) > MAX_NOTE:
        raise PanelError(400, "tooLong")
    return value.replace("\r\n", "\n")


def save(store, body: dict) -> dict:
    """body.hash: the version the page's text comes from; a text that is there already needs none (its answer was lost).
    body.keepOther: the user chose their own text over another version they were shown: that one goes to the trash."""
    rel, new, base = body.get("path"), text(body), body.get("hash")
    if not isinstance(rel, str) or not isinstance(base, str):
        raise PanelError(400, "badInput")

    try:
        store.update(rel, lambda old: swapped(store, rel, old, new, base, body.get("keepOther") is True), LOCK, None)
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    except FileNotFoundError:
        raise PanelError(404, "notFound")
    return note(store, rel)


def swapped(store, rel: str, old: str, new: str, base: str, keepOther: bool) -> str:
    """new, when old is the version the page's text comes from; the rule of both editors (Notes, Files)."""
    if old != new and digest(old) != base:
        raise PanelError(409, "changedMeanwhile")
    if keepOther and old != new:
        from trash import trash  # noqa: PLC0415
        trash.keepText(store.brain, rel, old)
    return new


def create(store, body: dict) -> dict:
    """New note in folder, named by its kind and today (core/names.py: note, private under private/, task in tasks/),
    with the text given (the quick note's first words) or empty."""
    folder, first = body.get("folder", "notes"), body.get("text", "")
    if not isinstance(folder, str) or not isinstance(first, str):
        raise PanelError(400, "badInput")
    if len(first) > MAX_NOTE:
        raise PanelError(400, "tooLong")
    made = once.before(store, body.get("id"))  # sent again: the note it made, as it is now
    if not made or not (store.brain / made).is_file():
        made = fresh(store, folder.strip("/"), first.replace("\r\n", "\n"))
        once.done(store, body.get("id"), made)
    return note(store, made)


def fresh(store, folder: str, text: str) -> str:
    """Write text to a new note in folder; its path. One at a time: two pages never get the same name."""
    try:
        store.path((f"{folder}/" if folder else "") + "x.md")  # a folder the web may write to
        kind = names.kindFor(folder)
        with lock.held(store.brain, "tasks" if kind == "task" else "newNote"):  # a task's name: also taken by `brain task add`
            made = store.now()
            rel = store.rel(names.writeNew(store.brain / folder if folder else store.brain, kind, store.brain, text,
                                           lambda p: store.journal([store.rel(p)]), made))
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    return rel


def sameStill(store, rel: str, base) -> None:
    """Sent later (web/src/lib/queue.ts): a note that changed after the user chose to delete it stays; the page asks."""
    if isinstance(base, str) and base and store.path(rel).is_file() and digest(store.read(rel)) != base:
        raise PanelError(409, "changedMeanwhile")


def trashNote(store, body: dict) -> dict:
    rel = body.get("path")
    if not isinstance(rel, str):
        raise PanelError(400, "badInput")
    from trash import trash  # noqa: PLC0415
    from web.panels.trash import refusal  # noqa: PLC0415
    try:
        dst = store.trash(rel, LOCK, lambda: sameStill(store, rel, body.get("hash")))
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    except trash.TrashError as e:  # memory/, root files ...: never to the trash
        raise refusal(e) from None
    return {**tree(store), "trashed": dst.removeprefix("trash/")}  # the Trash id: the page offers Undo


ACTIONS = {"save": save, "create": create, "trash": trashNote, "pin": pin}
