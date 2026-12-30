"""Shared test setup: path to runtime/ (feature folders import as `capture`, `context` ...), CLI runner."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "runtime"
BRAIN = RUNTIME / "brain.py"
REAL_DATA = os.environ.get("LOCALAPPDATA", "")  # before the override: the web venv lives there
os.environ["TEMP"] = os.environ["TMP"] = tempfile.tempdir = os.path.realpath(tempfile.gettempdir())  # no Windows short name (RUNNER~1)
DATA = tempfile.TemporaryDirectory()  # backups and state go here, never to the real %LOCALAPPDATA%
os.environ["BRAIN_RELEASE_API"] = ""  # no test asks GitHub
os.environ["LOCALAPPDATA"] = DATA.name  # also for runtime modules imported in-process (core/paths.py)
os.environ.pop("BRAIN_SKIP", None)  # a nested run must still test the hooks
os.environ.pop("BRAIN_AGENT_JOB", None)  # the tests may be run by a session of the page
os.environ["BRAIN_NO_BACKGROUND"] = "1"  # no background index build that keeps temp brains in use (tests clear it)
os.environ["BRAIN_NO_SERVICE"] = "1"  # brain sync never installs a real scheduled task / systemd unit or service

if str(RUNTIME) not in sys.path:
    sys.path.insert(0, str(RUNTIME))


def run(*args, data=None, input=None, cwd=None):
    env = {**os.environ, "LOCALAPPDATA": data or DATA.name}
    return subprocess.run([sys.executable, str(BRAIN), *args], capture_output=True, text=True,
                          encoding="utf-8", env=env, input=input, cwd=cwd)


def _sharedConsole():
    """brain starts git and its other programs with CREATE_NO_WINDOW, so that no window shows. Windows then makes a hidden console for each,
    which takes as long as git itself. A test that has a console lets them use that one: nothing shows either."""
    import ctypes
    no = subprocess.CREATE_NO_WINDOW
    if not ctypes.windll.kernel32.GetConsoleProcessList((ctypes.c_uint * 1)(), 1):
        return
    real = subprocess.Popen.__init__

    def init(self, *args, creationflags=0, **kw):
        real(self, *args, creationflags=creationflags & ~no if creationflags == no else creationflags, **kw)
    subprocess.Popen.__init__ = init


if os.name == "nt" and not os.environ.get("BRAIN_TESTS_OWN_CONSOLE"):
    _sharedConsole()
