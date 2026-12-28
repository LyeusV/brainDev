"""A small cross-process lock for brain code that reads a file and writes it back (card archive, deploy,
links.json). Agents' own edits are not locked (Claude's Edit refuses a file changed since it was read).

  with lock.held(brain, "cards"):   # raises Busy after WAIT seconds

The operating system holds the lock (0.25.0: msvcrt on Windows, flock elsewhere) on a file that stays: when the owner
ends in any way (killed, power cut) the lock is free at once, a slow owner never loses it, and two waiters can never both
get it. Until 0.24 the file's existence was the lock, and a leftover had to be guessed from pid, time and host.
Where: .git/brain/locks/ of a synced brain (a web container and its host share that folder), else DATA_DIR/locks/. The
file's text (pid, time, host) is only for people.
"""

import errno
import hashlib
import os
import socket
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from core import paths

WAIT = 3.0     # seconds to wait for a busy lock
STEP = 0.05
FAR = 1 << 30  # Windows locks a byte range and hides it from readers: one far behind the text


class Busy(Exception):
    """Another process holds the lock."""


def lockPath(brain: Path, name: str) -> Path:
    shared = Path(brain) / ".git" / "brain"
    if shared.is_dir():
        return shared / "locks" / f"{name}.lock"
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "locks" / f"{key}-{name}.lock"


def tryLock(fd: int) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt  # noqa: PLC0415
            os.lseek(fd, FAR, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl  # noqa: PLC0415
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as e:
        if e.errno in (errno.ENOLCK, errno.EOPNOTSUPP, errno.ENOSYS):
            return True  # a file system without locks: better to work unlocked than never
        return False


def openFile(path: Path) -> int | None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
    except PermissionError:  # made by another user (a container's root): flock needs no write access
        try:
            return os.open(path, os.O_RDONLY)
        except OSError:
            return None


def acquire(path: Path, wait: float = WAIT) -> int | None:
    """The locked file's descriptor, for release(). None: no lock, because the file is not there and this program may not make it
    (Codex's sandbox writes only in the project). A lock file stays once made, so nobody holds this one: go on without."""
    end, refused = time.monotonic() + wait, 0
    while True:
        fd = openFile(path)
        if fd is not None:
            refused = 0
            if tryLock(fd) and sameFile(fd, path):
                say(fd)
                return fd
            os.close(fd)
        elif not os.path.lexists(path):
            refused += 1
            if refused > 4:  # not only a file that is just being deleted
                return None
        else:
            refused = 0
        if time.monotonic() >= end and not refused:
            raise Busy(path.name)
        time.sleep(STEP)


def sameFile(fd: int, path: Path) -> bool:
    """Not a file that was deleted (somebody emptied the data folder) before we locked it."""
    try:
        return os.path.samestat(os.fstat(fd), os.stat(path))
    except OSError:
        return False


def say(fd: int) -> None:
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        os.truncate(fd, 0)
        os.write(fd, f"{os.getpid()} {time.time():.0f} {socket.gethostname()}\n".encode())
    except OSError:
        pass


def release(fd: int | None) -> None:
    if fd is None:
        return
    if sys.platform == "win32":  # closing frees it too, but Windows does not promise when
        import msvcrt  # noqa: PLC0415
        try:
            os.lseek(fd, FAR, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        except OSError:
            pass
    os.close(fd)


@contextmanager
def heldPath(path: Path, wait: float = WAIT):
    fd = acquire(path, wait)
    try:
        yield
    finally:
        release(fd)


@contextmanager
def held(brain: Path, name: str, wait: float | None = None):
    with heldPath(lockPath(brain, name), WAIT if wait is None else wait):
        yield
