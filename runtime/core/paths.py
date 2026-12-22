"""Where things are: the runtime folder, the brain (or brainDev) around it, and the disposable data folder.

The runtime folder is brainDev/runtime/ in development and <brain>/.brain/ in a brain; ROOT is its parent.
DATA_DIR holds only data that can be lost without harm (K6); LOCALAPPDATA overrides it.
"""

import os
import sys
from pathlib import Path

RUNTIME_DIR = ".brain"  # the runtime folder's name inside a brain
RUNTIME = Path(__file__).resolve().parent.parent
ROOT = RUNTIME.parent  # the brain when deployed, brainDev in development
DEPLOYED = RUNTIME.name == RUNTIME_DIR


def dataDir() -> Path:
    """Disposable per-machine data (K6): %LOCALAPPDATA%\\brain on Windows (LOCALAPPDATA also overrides it elsewhere,
    tests), $XDG_STATE_HOME/brain or ~/.local/state/brain on Linux, ~/Library/Application Support/brain on macOS."""
    if os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / "brain"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "brain"
    if os.name == "nt":
        return Path.home() / "AppData" / "Local" / "brain"
    return Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "brain"


DATA_DIR = dataDir()


def isBrain(target: Path) -> bool:
    return (target / "AGENTS.md").is_file() and (target / "memory").is_dir()


ROLLING = ".btRollback.tmp"  # in the brain while `rollback --all` runs; the name of a temp file: sync, search, backups skip it


def rollingBack(brain: Path) -> bool:
    """A `rollback --all` runs now or was cut short: some folders may be missing until it is finished (install/rollback.py)."""
    return (Path(brain) / ROLLING / "plan.json").is_file()
