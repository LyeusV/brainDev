"""Is the user at this computer? Seconds since the last key or mouse input: Windows counts it itself (a locked screen gets
none); on Linux the terminal the agent runs in knows when it was last typed in (the same as `w`). None: not known."""

import os
import sys
import time


def terminal() -> str:
    """Linux: the terminal of this process or of the nearest one above it that has one."""
    if not sys.platform.startswith("linux"):
        return ""
    pid = os.getpid()
    for _ in range(12):
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
                fields = f.read().rpartition(")")[2].split()
            parent, tty = int(fields[1]), int(fields[4])
        except (OSError, ValueError, IndexError):
            return ""
        major, minor = tty >> 8 & 0xFFF, tty & 0xFF | tty >> 12 & 0xFFF00
        if tty:
            path = f"/dev/pts/{minor + 256 * (major - 136)}" if 136 <= major <= 143 else f"/dev/tty{minor}" if major == 4 else ""
            return path if path and os.path.exists(path) else ""
        if parent <= 1:
            return ""
        pid = parent
    return ""


def idle(tty: str | None = None) -> float | None:
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415

        class Info(ctypes.Structure):
            _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]
        info = Info(ctypes.sizeof(Info), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return None
        return ((ctypes.windll.kernel32.GetTickCount() - info.tick) & 0xFFFFFFFF) / 1000
    try:
        path = terminal() if tty is None else tty
        return max(0.0, time.time() - os.stat(path).st_atime) if path else None
    except OSError:
        return None
