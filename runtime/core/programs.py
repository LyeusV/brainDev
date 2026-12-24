"""Finding a program by its name."""

import os
import shutil
import sys


def which(name: str) -> str | None:
    """shutil.which, but never from the current folder: on Windows it looks there first (Python 3.10 and 3.11 whatever the
    environment says, core/__init__.py)."""
    if sys.platform != "win32":
        return shutil.which(name)
    for folder in filter(os.path.isabs, os.get_exec_path()):
        for end in ("", *os.environ.get("PATHEXT", ".COM;.EXE;.BAT;.CMD").split(os.pathsep)):
            file = os.path.join(folder, name + end)
            if (end or os.path.splitext(name)[1]) and os.path.isfile(file):
                return file
    return None
