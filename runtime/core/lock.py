"""A small cross-process lock for brain code that reads a file and writes it back (card archive, migrate, deploy,
links.json). Agents' own edits are not locked (Claude's Edit refuses a file changed since it was read).

  with lock.held(brain, "cards"):   # raises Busy after WAIT seconds

The lock is a file in DATA_DIR/locks/ (K6: disposable), created with O_EXCL; it holds the owner's pid and time.
A lock older than STALE seconds (a killed process) is broken. Removing a lock file never touches a note.
"""

import hashlib
import os
import time
from contextlib import contextmanager
from pathlib import Path

from core import paths

WAIT = 3.0     # seconds to wait for a busy lock
STEP = 0.05
STALE = 60.0   # seconds: older lock files are left over by a killed process


class Busy(Exception):
    """Another process holds the lock."""


def lockPath(brain: Path, name: str) -> Path:
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "locks" / f"{key}-{name}.lock"


def acquire(path: Path, wait: float = WAIT, stale: float = STALE) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    end = time.monotonic() + wait
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(fd, "w") as f:
                f.write(f"{os.getpid()} {time.time():.0f}\n")
            return
        except FileExistsError:
            try:
                if time.time() - path.stat().st_mtime > stale:
                    path.unlink()  # a killed process left it
                    continue
            except FileNotFoundError:
                continue  # released meanwhile
            except PermissionError:
                pass
        except PermissionError:
            pass  # Windows: the file is being removed right now
        if time.monotonic() >= end:
            raise Busy(path.name)
        time.sleep(STEP)


@contextmanager
def held(brain: Path, name: str, wait: float = WAIT):
    path = lockPath(brain, name)
    acquire(path, wait)
    try:
        yield
    finally:
        try:
            path.unlink()
        except OSError:
            pass  # gone already or locked by a reader: STALE breaks it later


@contextmanager
def heldPath(path: Path, wait: float = WAIT, stale: float = STALE):
    """The same lock at a given path (sync keeps its lock in the clone's .git/brain/, shared with a web container)."""
    acquire(path, wait, stale)
    try:
        yield
    finally:
        try:
            path.unlink()
        except OSError:
            pass
