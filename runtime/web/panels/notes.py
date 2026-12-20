"""Notes: the folder tree, one note (text + version hash), save with a version check, new note, move to trash.

A save sends the hash of the version the page opened; if the file changed since (an agent, the other machine
through sync), 409 changedMeanwhile with the current text, and nothing is overwritten. Delete = brain trash (K17).
"""

import hashlib

from web.panels.base import PanelError, frontmatter
from web.store import NotAllowed

NAME = "notes"
LOCK = "notes"
MAX_NOTE = 1_000_000  # characters of a note saved from the page
MAX_TITLE = 120
HEAD = 2048  # bytes read per note for the list's title and preview
PREVIEW = 140  # characters of the preview line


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
            modified = path.stat().st_mtime
        except OSError:
            modified = 0
        title, preview = head(path)
        notes.append({"path": rel, "folder": folder, "name": path.stem, "title": title or path.stem,
                      "preview": preview, "modified": modified, "private": store.isPrivate(rel)})
    return {"folders": sorted(folders), "notes": notes}


def head(path) -> tuple[str, str]:
    """The note's `# title` (frontmatter title first) and its first words of text, from its first HEAD bytes."""
    try:
        with open(path, "rb") as f:
            text = f.read(HEAD).decode("utf-8-sig", errors="ignore")
    except OSError:
        return "", ""
    fm = frontmatter(text)
    if text.startswith("---") and (end := text.find("\n---", 3)) != -1:
        text = text[end + 4:]
    title = fm.get("title", "").strip("\"'")
    words = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if not title and line.startswith("# "):
            title = line[2:].strip()
            continue
        if line.startswith("#"):
            line = line.lstrip("#").strip()
        words.append(line)
        if sum(len(w) for w in words) > PREVIEW:
            break
    preview = " ".join(" ".join(words).split())
    return title[:MAX_TITLE], preview[:PREVIEW]


def note(store, rel: str) -> dict:
    try:
        text = store.read(rel)
        modified = store.path(rel).stat().st_mtime
    except NotAllowed as e:
        raise PanelError(404 if str(e) == "missing" else 403, "notAllowed")
    return {"path": rel, "text": text, "hash": digest(text), "modified": modified, "private": store.isPrivate(rel)}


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
    rel, new, base = body.get("path"), text(body), body.get("hash")
    if not isinstance(rel, str) or not isinstance(base, str):
        raise PanelError(400, "badInput")

    def change(old: str) -> str:
        if digest(old) != base:
            raise PanelError(409, "changedMeanwhile")
        return new
    try:
        store.path(rel)
        if not store.path(rel).is_file():
            raise PanelError(404, "notFound")
        store.update(rel, change, LOCK)
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    return note(store, rel)


def create(store, body: dict) -> dict:
    """New note from a title typed in any form ("phone test"): the title stays as `# phone test`, the file name
    is camelCase (phoneTest.md, phoneTest2.md if taken), never spaces or emoji. Optional first text under it."""
    from capture.capture import camelName  # noqa: PLC0415
    folder, title = body.get("folder", ""), body.get("title", body.get("name"))
    first = body.get("text", "")
    if not isinstance(folder, str) or not isinstance(title, str) or not isinstance(first, str):
        raise PanelError(400, "badInput")
    title = " ".join(title.split())
    title = title[:-3].rstrip() if title.lower().endswith(".md") else title
    if not title or len(title) > MAX_TITLE:
        raise PanelError(400, "badName")
    if len(first) > MAX_NOTE:
        raise PanelError(400, "tooLong")
    folder, stem = folder.strip("/"), camelName(title, "note")
    try:
        for n in range(1, 1000):
            name = f"{stem}{n if n > 1 else ''}.md"
            rel = f"{folder}/{name}" if folder else name
            if not store.path(rel).exists():
                break
        else:
            raise PanelError(409, "exists")
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    first = first.replace("\r\n", "\n").strip()
    store.write(rel, f"# {title}\n" + (f"\n{first}\n" if first else ""), LOCK)
    return note(store, rel)


def trashNote(store, body: dict) -> dict:
    rel = body.get("path")
    if not isinstance(rel, str):
        raise PanelError(400, "badInput")
    from trash import trash  # noqa: PLC0415
    try:
        dst = store.trash(rel, LOCK)
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    except trash.TrashError as e:  # memory/, root files ...: never to the trash
        raise PanelError(404 if e.code == "notFound" else 403, "notFound" if e.code == "notFound" else "cannotTrash")
    return {**tree(store), "trashed": dst.removeprefix("trash/")}  # the Trash id: the page offers Undo


ACTIONS = {"save": save, "create": create, "trash": trashNote}
