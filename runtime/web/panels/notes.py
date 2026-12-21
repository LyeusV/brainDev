"""Notes: the folder tree, one note (text + version hash), save with a version check, new note, move to trash.

A save sends the hash of the version the page opened; if the file changed since (an agent, the other machine
through sync), 409 changedMeanwhile with the current text, and nothing is overwritten. Delete = brain trash (K17).
"""

import hashlib
import re

from core import names
from web.panels.base import PanelError, frontmatter
from web.store import NotAllowed

NAME = "notes"
LOCK = "notes"
MAX_NOTE = 1_000_000  # characters of a note saved from the page
MAX_TITLE = 120
HEAD = 2048  # bytes read per note for the list's title and preview
PREVIEW = 140  # characters of the preview line
MARKS = re.compile(r"^(?:#{1,6}\s+|>\s*|[-*+]\s+\[[ xX]\]\s+|[-*+]\s+|\d+[.)]\s+)")  # line starts not shown
# [[a|b]] -> b, [[a]] -> a, [t](url) -> t, `x` -> x, ** and ~~ dropped: the preview is plain text
INLINE = re.compile(r"\[\[([^\]|#]*)(?:#[^\]|]*)?(?:\|([^\]]*))?\]\]|\[([^\]]*)\]\([^)]*\)|`([^`]*)`|\*\*|~~")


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
    if text.startswith("---"):  # frontmatter longer than HEAD: nothing of the text was read
        end = text.find("\n---", 3)
        text = text[end + 4:] if end != -1 else ""
    title = fm.get("title", "").strip("\"'")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not title:  # the first `# ` line, else the first line (core/names.py: the title is in the text)
        at = next((i for i, line in enumerate(lines) if line.startswith("# ")), None)
        if at is None and lines:
            title = MARKS.sub("", lines[0]).strip()
            lines = lines[1:]
        elif at is not None:
            title = lines.pop(at)[2:].strip()
    words = []
    for line in lines:
        line = plain(MARKS.sub("", line))
        if line:
            words.append(line)
        if sum(len(w) for w in words) > PREVIEW:
            break
    preview = " ".join(" ".join(words).split())
    return plain(title)[:MAX_TITLE], preview[:PREVIEW]


def plain(line: str) -> str:
    """A line without its inline Markdown: [[a|b]] -> b, [t](u) -> t, `x` -> x, no ** or ~~."""
    return INLINE.sub(lambda m: m.group(2) or m.group(1) or m.group(3) or m.group(4) or "", line).strip()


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
    """New note in folder: name <kind>-<id>.md (core/names.py: note, private under private/, task in tasks/), never
    from the title. Title optional: given, the note starts `# title`; text optional (the quick note's first words)."""
    folder, title, first = body.get("folder", "notes"), body.get("title", ""), body.get("text", "")
    if not isinstance(folder, str) or not isinstance(title, str) or not isinstance(first, str):
        raise PanelError(400, "badInput")
    title = " ".join(title.split())
    if len(title) > MAX_TITLE:
        raise PanelError(400, "badName")
    if len(first) > MAX_NOTE:
        raise PanelError(400, "tooLong")
    folder = folder.strip("/")
    first = first.replace("\r\n", "\n")
    text = (f"# {title}\n" + (f"\n{first.strip(chr(10))}\n" if first.strip() else "")) if title else first
    try:
        store.path((f"{folder}/" if folder else "") + "x.md")  # a folder the web may write to
        path = names.fresh(store.brain / folder if folder else store.brain, names.kindFor(folder))
        rel = store.rel(path)
    except NotAllowed:
        raise PanelError(403, "notAllowed")
    store.write(rel, text, LOCK)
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
