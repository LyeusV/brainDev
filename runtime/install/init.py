"""brain init: create a new brain from template/, then deploy (run from brainDev only)."""

import shutil
import sys
from pathlib import Path

from core import pythonCheck
from install.deploy import TEMPLATE, deploy


def init(target: Path) -> None:
    if target.exists() and any(target.iterdir()):
        sys.exit(f"error: {target} is not empty. init only works on a new or empty folder.")
    shutil.copytree(TEMPLATE, target, dirs_exist_ok=True)
    print(f"created brain at {target}")
    deploy(target, makeBackup=False)
    if text := pythonCheck.warning():
        print(text)
