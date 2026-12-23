"""brain init: create a new brain from template/, then deploy (run from brainDev only)."""

import shutil
import sys
from pathlib import Path

import host
from core import pythonCheck
from install.deploy import TEMPLATE, deploy


def init(target: Path) -> None:
    if target.exists() and not target.is_dir():
        sys.exit(f"error: {target} is a file. Name a new or empty folder.")
    if target.exists() and any(target.iterdir()):
        sys.exit(f"error: {target} is not empty. init only works on a new or empty folder.")
    shutil.copytree(TEMPLATE, target, dirs_exist_ok=True)
    print(f"created brain at {target}")
    try:
        deploy(target, makeBackup=False)
    except SystemExit as e:  # init itself does not take a folder that is no longer empty
        sys.exit(f'{e.code}\nThe new brain is not complete yet. Finish it with: {host.PYTHON} runtime/brain.py deploy "{target}"')
    if text := pythonCheck.warning():
        print(text)
    print(nextSteps(target))


def nextSteps(brain: Path) -> str:
    """What a new user does now. The short `brain` command is there only after path on, in a new terminal."""
    run = f'{host.PYTHON} "{brain / ".brain" / "brain.py"}"'
    hotkey = "\n       brain hotkey on              Ctrl+Alt+B keeps a link, a text or a picture" if sys.platform == "win32" else ""
    return f"""
Next steps:
  1. Open your AI (Claude Code, Codex or Antigravity) in the folder {brain}
  2. Say: get to know me
  3. Optional, in a terminal: {run} path on
     then open a new terminal, there the short command works:{hotkey}
       brain sync init <address>    copies the brain to your own private GitHub repo"""
