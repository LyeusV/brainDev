"""A small cross-process lock for brain code that reads a file and writes it back (card archive, deploy,
links.json). Agents' own edits are not locked (Claude's Edit refuses a file changed since it was read).

  with lock.held(brain, "cards"):   # raises Busy after WAIT seconds

The lock is a file in DATA_DIR/locks/ (K6: disposable), created with O_EXCL; it holds the owner's pid, time and
host. A lock is broken at once when its owner is gone: same host and written before the last boot, or its pid no
longer runs (2026-12-21: a reboot mid-turn left the sync lock and sync waited 15 min). A lock of another host
(a web container) or without a host is broken only when older than STALE seconds. Removing a lock file never
touches a note.
"""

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
STALE = 60.0   # seconds: older lock files are left over by a killed process


class Busy(Exception):
    """Another process holds the lock."""


def bootTime() -> float | None:
    """Wall-clock time of the last boot, or None."""
    try:
        if sys.platform == "win32":
            import ctypes  # noqa: PLC0415
            k = ctypes.WinDLL("kernel32")
            k.GetTickCount64.restype = ctypes.c_uint64
            return time.time() - k.GetTickCount64() / 1000
        with open("/proc/uptime", encoding="ascii") as f:
            return time.time() - float(f.read().split()[0])
    except (OSError, ValueError, AttributeError, IndexError):
        return None


def pidAlive(pid: int) -> bool:
    """True when the process runs, or when that cannot be told (never break a lock on a guess)."""
    if pid <= 0:
        return True
    if pid == os.getpid():
        return True
    if sys.platform == "win32":
        try:
            import ctypes  # noqa: PLC0415
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.OpenProcess.restype = ctypes.c_void_p
            k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
            handle = k.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
            if not handle:
                return ctypes.get_last_error() != 87  # 87 (invalid parameter): no such process; 5: runs, not ours
            try:
                code = ctypes.c_uint32()
                k.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
                if not k.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code)):
                    return True
                return code.value == 259  # STILL_ACTIVE
            finally:
                k.CloseHandle.argtypes = [ctypes.c_void_p]
                k.CloseHandle(ctypes.c_void_p(handle))
        except (OSError, AttributeError):
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OSError):
        return True
    return True


def ownerGone(text: str, host: str | None = None, boot: float | None = None) -> bool:
    """The lock file text "pid time host" names a process of this host that no longer runs."""
    parts = text.split()
    if len(parts) < 3 or parts[2] != (host or socket.gethostname()):
        return False
    try:
        pid, stamp = int(parts[0]), float(parts[1])
    except ValueError:
        return False
    boot = bootTime() if boot is None else boot
    if boot is not None and stamp < boot - 5:
        return True
    return not pidAlive(pid)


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
                f.write(f"{os.getpid()} {time.time():.0f} {socket.gethostname()}\n")
            return
        except FileExistsError:
            try:
                if time.time() - path.stat().st_mtime > stale or ownerGone(readText(path)):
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


def release(path: Path) -> None:
    """Remove our lock file. Windows refuses while another process that waits for it reads it: try again, or the lock
    of a process that goes on running would stay until STALE."""
    for _ in range(100):
        try:
            path.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.01)


def readText(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


@contextmanager
def held(brain: Path, name: str, wait: float = WAIT):
    path = lockPath(brain, name)
    acquire(path, wait)
    try:
        yield
    finally:
        release(path)


@contextmanager
def heldPath(path: Path, wait: float = WAIT, stale: float = STALE):
    """The same lock at a given path (sync keeps its lock in the clone's .git/brain/, shared with a web container)."""
    acquire(path, wait, stale)
    try:
        yield
    finally:
        release(path)
