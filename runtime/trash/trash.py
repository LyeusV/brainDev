"""brain trash / restore: nothing is deleted for good unless the user empties the trash.

  trash/YYYY-MM-DD-HHmm/<old path>   where and when it came from is in the path; no list file
  (a second trash of the same path in the same minute: YYYY-MM-DD-HHmm-2/, so nothing is overwritten)
  a deleted plan item is a small file there too; restoring it puts its lines back into the plan (tasks/planItems.py)

The functions without sys.exit (moveOne, restoreOne, deleteForGood, entries) serve the web page's Trash screen; deleting
for good there is the user's own act: one file or the whole trash, each confirmed on the page (K17).
"""

import contextlib
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from core import fsUtil, names
from tasks import planItems, repeats

TRASH = "trash"


class TrashError(Exception):
    """A refusal for the user; code: cannotTrash, notFound, exists, notAllowed, busy."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def refusedRel(rel: Path) -> bool:
    """trash/, memory/, dot folders and the root's upper-case files (AGENTS.md ...) never go to the trash."""
    return (rel.parts[0] in (TRASH, "memory") or rel.parts[0].startswith(".")
            or len(rel.parts) == 1 and rel.suffix == ".md" and rel.stem.isupper())


def freePlace(brain: Path, rel: str, stamp: str | None = None) -> Path:
    """trash/<stamp>/<rel>, not used yet."""
    stamp = stamp or datetime.now().strftime("%Y-%m-%d-%H%M")
    folder, n = stamp, 2
    while (brain / TRASH / folder / rel).exists():
        folder, n = f"{stamp}-{n}", n + 1
    return brain / TRASH / folder / rel


def keepText(brain: Path, rel: str, text: str) -> str:
    """Write text to the trash as rel (a deleted part of a note, not a file of its own); its id (stamp/rel)."""
    dst = freePlace(brain, rel)
    fsUtil.atomicWrite(dst, text, root=brain)
    return dst.relative_to(brain / TRASH).as_posix()


def putItemBack(brain: Path, rel: str, f: Path) -> str | None:
    """rel is a deleted plan item: its lines go back into that day's plan; the plan's path. None: an ordinary file."""
    if repeats.TRASHED.match(rel):
        out = repeats.putBack(brain, fsUtil.readNote(f))
        fsUtil.unlink(f)
        return out
    m = planItems.TRASHED.match(rel)
    if not m:
        return None
    raw = fsUtil.readNote(f)
    fsUtil.rewrite(names.dayPath(brain, "plans", m.group(1)), lambda old: planItems.putBack(old, int(m.group(2)), raw), brain,
                   f"# {m.group(1)}\n\n## Plan\n")
    fsUtil.unlink(f)  # its text is in the plan again
    return names.dayRel("plans", m.group(1))


def carry(src: Path, dst: Path) -> None:
    """Move src to dst, never over a file. A rename: one that another program holds open moves whole or not at all."""
    src, dst = Path(fsUtil.longPath(src)), Path(fsUtil.longPath(dst))
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        fsUtil.replace(src, dst, expect=None)
    except fsUtil.Changed:
        raise TrashError("exists", f"{dst.name}: a file is already there; not overwritten") from None
    except PermissionError:
        raise TrashError("busy", f"{src.name} is open in another program; close it and try again") from None
    except OSError:  # a folder of the brain on another disk
        shutil.move(str(src), str(dst))


def moveOne(brain: Path, src: Path, stamp: str | None = None) -> str:
    """Move one file or folder inside the brain to trash/<stamp>/<old path>; returns the trash path (rel)."""
    brain = brain.resolve()
    src = src.resolve()
    if brain not in src.parents:
        raise TrashError("notAllowed", f"{src} is not inside the brain.")
    rel = src.relative_to(brain)
    if refusedRel(rel):
        raise TrashError("cannotTrash", f"{rel.as_posix()} cannot go to the trash.")
    if not os.path.exists(fsUtil.longPath(src)):
        raise TrashError("notFound", f"{rel.as_posix()} does not exist.")
    dst = freePlace(brain, rel.as_posix(), stamp)
    try:
        fsUtil.check(dst, brain)
    except fsUtil.WriteRefused as e:
        raise TrashError("notAllowed", str(e)) from None
    try:
        carry(src, dst)
    except TrashError:
        removeEmpty(brain / TRASH)  # the folder made for it
        raise
    return dst.relative_to(brain).as_posix()


def move(brain: Path, paths: list[str]) -> None:
    stamp, bad = datetime.now().strftime("%Y-%m-%d-%H%M"), 0
    for raw in paths:
        here = Path.cwd() / raw  # relative paths: from the current folder, else from the brain
        src = (here if os.path.exists(fsUtil.longPath(here)) else brain / raw).resolve()
        try:
            dst = moveOne(brain, src, stamp)
        except TrashError as e:  # the others still go
            print(f"error: {e}", file=sys.stderr)
            bad = 1
            continue
        print(f"trashed {src.relative_to(brain.resolve()).as_posix()} -> {dst}")
    if bad:
        sys.exit(1)


def refused(brain: Path, dst: Path) -> None:
    """Stop if dst is outside the brain (also through a link) or has a bad name."""
    try:
        fsUtil.check(dst, brain)
    except fsUtil.WriteRefused as e:
        sys.exit(f"error: {e}")


def items(brain: Path) -> list[tuple[str, str]]:
    """(stamp, old path) of every trashed file, newest first."""
    root = brain / TRASH
    if not root.is_dir():
        return []
    days = [Path(fsUtil.longPath(d)) for d in root.iterdir() if d.is_dir()]  # longPath: files over 260 letters count too
    out = [(d.name, f.relative_to(d).as_posix()) for d in days for f in d.rglob("*") if f.is_file()]
    return sorted(out, key=lambda x: (x[0], x[1]), reverse=True)


def entries(brain: Path) -> list[dict]:
    """Every trashed file for the page: id (stamp/old path), stamp, path, size, modified; newest first."""
    out = []
    for stamp, rel in items(brain):
        f = Path(fsUtil.longPath(brain / TRASH / stamp / rel))
        try:
            st = f.stat()
        except OSError:
            continue
        item = planItems.TRASHED.match(rel)  # a plan item shows its own text
        try:
            text = planItems.ITEM.match(fsUtil.readNote(f).split("\n")[0]) if item else None
        except OSError:  # held by another program: listed by its name
            text = None
        try:
            again = repeats.parse(fsUtil.readNote(f).replace("\r\n", "\n")) if repeats.TRASHED.match(rel) else []
        except OSError:
            again = []
        out.append({"id": f"{stamp}/{rel}", "stamp": stamp, "path": rel, "size": st.st_size, "modified": st.st_mtime,
                    "item": text.group(4) if text else again[0].text if again else "", "day": item.group(1) if item else again[0].day if again else ""})
    return out


def trashed(brain: Path, ident: str) -> tuple[str, str, Path]:
    """(stamp, rel, file) of one trashed file named by its id, or TrashError. Never outside trash/."""
    ident = (ident or "").replace("\\", "/").strip("/")
    stamp, _, rel = ident.partition("/")
    if not stamp or not rel or any(p in ("", ".", "..") for p in ident.split("/")) or ":" in ident:
        raise TrashError("notAllowed", "bad trash id")
    root = (brain / TRASH).resolve()
    f = Path(fsUtil.longPath(root / stamp / rel))
    if not fsUtil.inside(root / stamp / rel, root) or fsUtil.isLink(f) or not f.is_file():
        raise TrashError("notFound", f"{ident} is not in the trash")
    return stamp, rel, f


def restoreOne(brain: Path, ident: str) -> str:
    """Put one trashed file back at its old path (never over an existing file); returns that path."""
    stamp, rel, f = trashed(brain, ident)
    if plan := putItemBack(brain, rel, f):
        removeEmpty(brain / TRASH)
        return plan
    dst = brain / rel
    if dst.exists():
        raise TrashError("exists", f"{rel}: a file is already there; not overwritten")
    try:
        fsUtil.check(dst, brain)
    except fsUtil.WriteRefused as e:
        raise TrashError("notAllowed", str(e)) from None
    carry(f, dst)
    removeEmpty(brain / TRASH)
    return rel


def tellSync(brain: Path, idents: list[str]) -> None:
    """These (stamp/rel) go for good because the user said so: no machine may take them for lost."""
    from sync import guard  # noqa: PLC0415
    guard.noteEmptied(brain, [rel for i in idents if (rel := guard.went(f"{TRASH}/{i}"))])


def deleteForGood(brain: Path, idents: list[str]) -> list[str]:
    """Delete these trashed files for good (the user's own act on the Trash screen); the ids that could not be deleted
    (another program holds them). One that is gone already counts as deleted."""
    left = []
    tellSync(brain, [i.replace("\\", "/").strip("/") for i in idents])
    for ident in idents:
        try:
            fsUtil.unlink(trashed(brain, ident)[2])
        except TrashError as e:
            if e.code != "notFound":
                raise
        except OSError:
            left.append(ident)
    removeEmpty(brain / TRASH)
    return left


def restore(brain: Path, path: str | None) -> None:
    found = items(brain)
    if not path:
        shown = [f"{stamp}/{rel}" for stamp, rel in found if not fsUtil.isPrivate(rel)]
        if len(shown) < len(found):  # an agent may read this list
            shown.append(f"(and {len(found) - len(shown)} files of private/: their names are in {TRASH}/)")
        print("\n".join(shown) or "trash is empty")
        return
    path = path.replace("\\", "/").removeprefix(f"{TRASH}/").rstrip("/")
    match = [(s, r) for s, r in found if f"{s}/{r}" == path or r == path or f"{s}/{r}".startswith(path + "/")
             or r.startswith(path + "/")]
    if not match:
        sys.exit(f"error: {path} is not in the trash; see brain restore")
    said = (lambda rel: rel) if fsUtil.isPrivate(f"{path}/x") else fsUtil.inWords  # a file of private/ that was not asked for by name
    stamp = match[0][0]  # newest
    moved = 0
    for s, rel in match:
        if s != stamp:
            continue
        if plan := putItemBack(brain, rel, brain / TRASH / s / rel):
            print(f"restored a plan item into {plan}")
            moved += 1
            continue
        dst = brain / rel
        if dst.exists():
            print(f"skipped {said(rel)}: a file is already there; not overwritten")
            continue
        refused(brain, dst)
        try:
            carry(brain / TRASH / s / rel, dst)
        except TrashError as e:
            print(f"skipped {said(rel)}: {e if said(rel) == rel else e.code}")
            continue
        print(f"restored {said(rel)}")
        moved += 1
    removeEmpty(brain / TRASH)
    if moved < sum(1 for s, _ in match if s == stamp):
        sys.exit(1)


def empty(brain: Path, yes: bool) -> None:
    found = items(brain)
    if not found:
        print("trash is empty")
        return
    if not yes:
        try:
            answer = input(f"delete {len(found)} files in trash/ for good? type yes: ")
        except EOFError:  # nobody there to answer
            print()
            answer = ""
        if answer.strip().lower() != "yes":
            print("nothing deleted")
            return
    tellSync(brain, [f"{stamp}/{rel}" for stamp, rel in found])
    left = []
    for stamp, rel in found:
        try:
            fsUtil.unlink(brain / TRASH / stamp / rel)
        except FileNotFoundError:
            continue
        except OSError:
            left.append(f"{stamp}/{rel}")
    removeEmpty(brain / TRASH)  # only what was counted above goes: a note may have come into the trash meanwhile
    print(f"deleted {len(found) - len(left)} files")
    if left:
        sys.exit(f"error: {len(left)} files are open in another program, close it and run again: {', '.join(map(fsUtil.inWords, left[:5]))}")


def removeEmpty(root: Path) -> None:
    root = Path(fsUtil.longPath(root))
    if not root.is_dir():
        return
    for d in [*sorted((p for p in root.rglob("*") if p.is_dir()), reverse=True), root]:
        if not any(d.iterdir()):
            with contextlib.suppress(OSError):  # something came into it right now
                d.rmdir()
