"""What the operating system has to do for the connector: no sleep while an agent works, and nothing left running when the connector
is killed."""

import shutil
import subprocess
import sys

_inhibit = None


def awake(on: bool) -> None:
    """Call it again and again from the same thread. A closed lid or an empty battery still wins."""
    global _inhibit
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (1 if on else 0))  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        return
    if on and _inhibit is None and shutil.which("systemd-inhibit"):
        try:
            _inhibit = subprocess.Popen(["systemd-inhibit", "--what=sleep:idle", "--who=brain", "--why=an agent works", "sleep", "infinity"],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    elif not on and _inhibit is not None:
        _inhibit.terminate()
        _inhibit.wait()
        _inhibit = None


def endTogether() -> None:
    """Windows: the agents this process starts end with it, however it ends (a job object). Linux: systemd ends the whole group."""
    if sys.platform != "win32":
        return
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    class Basic(ctypes.Structure):
        _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("flags", wintypes.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                    ("e", wintypes.DWORD), ("f", ctypes.c_size_t), ("g", wintypes.DWORD), ("h", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("i", ctypes.c_size_t), ("j", ctypes.c_size_t), ("k", ctypes.c_size_t), ("l", ctypes.c_size_t)]
    k = ctypes.windll.kernel32
    k.CreateJobObjectW.restype = k.GetCurrentProcess.restype = ctypes.c_void_p
    job, info = k.CreateJobObjectW(None, None), Extended()
    info.basic.flags = 0x2000 | 0x800  # KILL_ON_JOB_CLOSE, BREAKAWAY_OK (the connector's own successor leaves it)
    if job and k.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
        k.AssignProcessToJobObject(ctypes.c_void_p(job), ctypes.c_void_p(k.GetCurrentProcess()))
