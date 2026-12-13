"""Where things are: the runtime folder, the brain (or brainDev) around it, and %LOCALAPPDATA%\\brain.

The runtime folder is brainDev/runtime/ in development and <brain>/.brain/ in a brain; ROOT is its parent.
DATA_DIR holds only data that can be lost without harm (K6); LOCALAPPDATA overrides it.
"""

import os
from pathlib import Path

RUNTIME_DIR = ".brain"  # the runtime folder's name inside a brain
RUNTIME = Path(__file__).resolve().parent.parent
ROOT = RUNTIME.parent  # the brain when deployed, brainDev in development
DEPLOYED = RUNTIME.name == RUNTIME_DIR
DATA_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "brain"


def isBrain(target: Path) -> bool:
    return (target / "AGENTS.md").is_file() and (target / "memory").is_dir()
