"""brain rollback: put back the system files (or the whole brain) from a deploy backup."""

import shutil
import sys
from pathlib import Path

from clients import agents
from core import fsUtil
from install import update
from install.deploy import MANAGED_FILES, RUNTIME_DIR, SKILL_PREFIX, SKILLS_TARGETS


def rollback(brain: Path, name: str | None, listOnly: bool, whole: bool = False) -> None:
    """Put the system files of a backup back. Notes and memory stay as they are now.
    whole: put the whole brain back (notes too); the current state is backed up first, .git stays."""
    found = update.backups(brain)
    if listOnly or not found:
        print("\n".join(f"{b.name}  version {update.installed(b).get('version', '?')}" for b in found)
              or f"no backups in {update.backupDir(brain)}")
        return
    src = next((b for b in found if b.name == name), None) if name else found[0]
    if src is None:
        sys.exit(f"error: no backup {name}; see brain rollback --list")
    if whole:
        before = update.backup(brain, protect=src)
        for p in brain.iterdir():
            if p.name != ".git":
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in src.iterdir():
            if p.name != ".git":
                shutil.copytree(p, brain / p.name) if p.is_dir() else fsUtil.copyFile(p, brain / p.name, root=brain)
        print(f"rolled back the whole brain to {src.name} (version {update.installed(brain).get('version', '?')}). "
              f"State before the rollback: {before}")
        return
    owned = [*MANAGED_FILES, *agents.brainFiles(brain), RUNTIME_DIR,
             *(f"{rel.as_posix()}/{SKILL_PREFIX}*" for rel in SKILLS_TARGETS)]
    for pattern in owned:
        for p in brain.glob(pattern):
            shutil.rmtree(p) if p.is_dir() else p.unlink()
        for p in src.glob(pattern):
            dst = brain / p.relative_to(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(p, dst) if p.is_dir() else fsUtil.copyFile(p, dst, root=brain)
    print(f"rolled back system files to {src.name} (version {update.installed(brain).get('version', '?')}); "
          f"notes untouched. Full copy of that time: {src}")
