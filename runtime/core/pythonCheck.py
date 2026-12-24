"""Does the command that hook files start really run a Python brain can use?

Finding it on the PATH is not enough: on Windows without Python, `python` is a Microsoft Store placeholder that runs nothing.
"""

import subprocess
from functools import lru_cache

from core import programs

OLDEST = (3, 10)  # README; brain.py checks the Python that runs it


@lru_cache(maxsize=None)
def problem(exe: str) -> str:
    """"" when exe runs Python OLDEST or newer, else what is wrong with it. Only the plain names are run: a hook file of a
    linked project may name any program, that one is only looked for."""
    path = programs.which(exe)
    if not path:
        return "which is not found"
    if exe not in ("python", "python3"):
        return ""
    try:
        r = subprocess.run([path, "-I", "-c", "import sys; print(*sys.version_info[:2])"], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        version = tuple(int(n) for n in r.stdout.split())
    except subprocess.TimeoutExpired:
        return ""  # a very busy computer proves nothing
    except (OSError, ValueError):
        version = ()
    if len(version) != 2:
        return "which does not run Python (on Windows often a Microsoft Store placeholder)"
    return "" if version >= OLDEST else f"which is Python {version[0]}.{version[1]}; brain needs {OLDEST[0]}.{OLDEST[1]} or newer"


def warning() -> str:
    """For init and setup: one text when this computer's hook files would not run, else ""."""
    import host  # noqa: PLC0415
    if not (wrong := problem(host.PYTHON)):
        return ""
    return (f"warning: brain's hooks start `{host.PYTHON}`, {wrong}. Until this is fixed the AI remembers nothing by itself.\n"
            f"  Fix: install Python so that `{host.PYTHON}` works in a new terminal (Windows: python.org installer, tick "
            "\"Add python.exe to PATH\"), then run brain doctor.")
