"""Replace many files of a brain, or none of them.

A program may hold a file open (Windows then refuses to replace it), a file may be read-only, the disk full. So the caller
first asks whether everything can be written (check: nothing is touched), then writes; when one file fails anyway, the ones
written before it get their old text back. A kill half way leaves a mix of two versions: brain.py then still runs
`brain update` and `brain rollback` (brain.py, incomplete), and either writes everything again.
"""

import os
import tempfile
import time
from pathlib import Path

from core import fsUtil


class Blocked(Exception):
    """Why the files were not replaced, for the user. mixed: some could not be put back either."""

    def __init__(self, message: str, mixed: bool = False):
        super().__init__(message)
        self.mixed = mixed


def whyNot(path: Path) -> str | None:
    """Why this file or folder cannot be replaced, moved or removed now; None: it can. Windows asks for the same rights to
    rename a thing to its own name (a folder: also for every file in it), and that changes nothing."""
    if os.name != "nt":
        return None if os.access(path.parent, os.W_OK | os.X_OK) else "is in a folder that cannot be written to"
    if path.is_file() and fsUtil.readOnly(path):
        return "is read-only"
    for attempt in range(fsUtil.RETRIES):  # an antivirus or a sync client lets go after a moment
        try:
            os.rename(path, path)
            return None
        except OSError as e:
            error = e
            if attempt < fsUtil.RETRIES - 1:
                time.sleep(fsUtil.RETRY_WAIT)
    return "is open in another program" if isinstance(error, PermissionError) else f"cannot be changed ({error.strerror})"


def busyPart(path: Path) -> Path:
    """The file in a folder that whyNot stumbled over (one try each), else the folder itself: a program works in it."""
    for f in fsUtil.walkFiles(path) if path.is_dir() else ():
        try:
            os.rename(f, f)
        except OSError:
            return f
    return path


class Changed(Exception):
    """A file is not what its new content was made from any more (the user, an agent or sync wrote it meanwhile); the ones
    written before it are as they were."""


def current(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def differs(path: Path, new: bytes | None) -> bool:
    return current(path) != new


def check(brain: Path, files: dict[str, bytes | None]) -> None:
    """Blocked when one of the files (path in the brain -> new content, None: remove) cannot be written."""
    folders = set()
    for rel, new in files.items():
        path = brain / rel
        try:
            if not differs(path, new):
                continue
            fsUtil.check(path, brain)
        except (OSError, fsUtil.WriteRefused) as e:
            raise Blocked(f"{rel} cannot be changed: {e}") from None
        if path.is_dir() or fsUtil.isLink(path):
            raise Blocked(f"{rel} is a {'link' if fsUtil.isLink(path) else 'folder'}; brain needs a file there")
        if path.is_file() and (why := whyNot(path)):
            raise Blocked(f"{rel} {why}")
        if new is not None:
            folders.add(next(p for p in path.parents if p.exists()))
    for folder in folders:
        try:
            tempfile.TemporaryFile(dir=folder, prefix=fsUtil.TEMP_PREFIX, suffix=fsUtil.TEMP_SUFFIX).close()
        except OSError as e:
            raise Blocked(f"the folder {folder} cannot be written to ({e.strerror})") from None


def put(brain: Path, rel: str, content: bytes | None) -> None:
    if content is None:
        (brain / rel).unlink(missing_ok=True)
    else:
        fsUtil.atomicWrite(brain / rel, content, root=brain)


def write(brain: Path, files: dict[str, bytes | None], turn: dict[str, int], seen: dict[str, bytes | None] | None = None) -> None:
    """Write them all; one that fails: the others get their old text back, then Blocked. turn: files that do not go in
    between, path -> when (below 0: first, above: last). seen: what the new contents were made from; a file that is
    another by now: the same, then Changed."""
    done, rel = [], ""
    try:
        for rel in sorted(files, key=lambda r: (turn.get(r, 0), r)):
            old = current(brain / rel)
            if old != files[rel]:
                if seen is not None and old != seen[rel]:
                    raise Changed(rel)
                done.append((rel, old))
                put(brain, rel, files[rel])
    except (OSError, fsUtil.WriteRefused, KeyboardInterrupt, Changed) as e:
        left = []
        for name, old in reversed(done):
            try:
                if differs(brain / name, old) and (seen is None or not differs(brain / name, files[name])):  # else: written by another one since
                    put(brain, name, old)
            except OSError:
                left.append(name)
        if isinstance(e, (KeyboardInterrupt, Changed)) and not left:
            raise
        raise Blocked(f"{rel} could not be written ({e})" + (f"; not put back: {', '.join(left)}" if left else ""), bool(left)) from None
