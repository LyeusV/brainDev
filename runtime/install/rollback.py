"""brain rollback: put back the system files (or the whole brain) from a deploy backup."""

import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

from clients import agents
from core import fsUtil, lock
from install import manifest, update, userBlock
from install.deploy import MANAGED_FILES, RUNTIME_DIR, manifestFiles, present, restartPrograms, tidy
from trash import trash

KEEP_IN_PLACE = {".git", trash.TRASH}  # --all: never moved nor overwritten
STATE = {f"{RUNTIME_DIR}/{update.VERSION_FILE}", f"{RUNTIME_DIR}/{manifest.FILE}"}  # deploy's own records


def trashStamp(brain: Path) -> str:
    """trash/<YYYY-MM-DD-HHmm> folder name, like brain trash; a suffix if that minute is taken."""
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    name, n = stamp, 2
    while (brain / trash.TRASH / name).exists():
        name, n = f"{stamp}-{n}", n + 1
    return name


def rollback(brain: Path, name: str | None, listOnly: bool, whole: bool = False) -> None:
    """Put the system files of a backup back. Notes and memory stay as they are now.
    whole: put the whole brain back (notes too). The current items move to trash/<stamp>/ first (K17: nothing
    is deleted) and are also backed up; .git and trash/ stay as they are."""
    found = update.backups(brain)
    if listOnly or not found:
        print("\n".join(f"{b.name}  version {update.installed(b).get('version', '?')}" for b in found)
              or f"no backups in {update.backupDir(brain)}")
        return
    src = next((b for b in found if b.name == name), None) if name else found[0]
    if src is None:
        sys.exit(f"error: no backup {name}; see brain rollback --list")
    try:
        with lock.held(brain, "deploy", wait=10):
            putBack(brain, src, whole)
    except lock.Busy:
        sys.exit(f"error: a deploy of {brain} is running; try again in a minute.")
    restartPrograms(brain)


def putBack(brain: Path, src: Path, whole: bool) -> None:
    if whole:
        before = update.backup(brain, protect=src)
        stamp = trashStamp(brain)
        moved = brain / trash.TRASH / stamp
        try:  # K17: current notes go to the trash, never deleted
            for p in sorted(brain.iterdir()):
                if p.name not in KEEP_IN_PLACE and not fsUtil.isLink(p):  # links are not in a backup: they stay
                    moved.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(p), str(moved / p.name))
        except OSError as e:
            sys.exit(f"error: rollback stopped ({e}); nothing deleted, already moved items are in "
                     f"{trash.TRASH}/{stamp}/ (brain restore {stamp})")
        for p in src.iterdir():
            if p.name not in KEEP_IN_PLACE and not os.path.lexists(brain / p.name):
                shutil.copytree(fsUtil.longPath(p), fsUtil.longPath(brain / p.name)) if p.is_dir() else fsUtil.copyFile(p, brain / p.name, root=brain)
        print(f"rolled back the whole brain to {src.name} (version {update.installed(brain).get('version', '?')}). "
              f"State before the rollback: {trash.TRASH}/{stamp}/ and {before}")
        return
    system(brain, src)
    print(f"rolled back system files to {src.name} (version {update.installed(brain).get('version', '?')}); "
          f"notes untouched. Full copy of that time: {src}")


def owned(brain: Path, names: list[str]) -> set[str]:
    """Files in the places deploy owns that deploy wrote (manifest). A brain without a manifest: all of them."""
    known = manifestFiles(brain) | set(manifest.templates(brain))
    here = {*names, *present(brain), *manifest.templates(brain)}
    return {rel for rel in here if (brain / rel).is_file() and (rel in known or rel in STATE or not known)}


def system(brain: Path, src: Path) -> None:
    """The system files of the backup back. What deploy never wrote (own brain-* skills, files in .brain/) and the user
    rules in AGENTS.md stay; a system file or template the user changed is copied to trash/ first (K17)."""
    names = [*MANAGED_FILES, *agents.brainFiles(brain)]
    now, old = owned(brain, names), owned(src, names)
    old |= {rel for rel in manifest.templates(brain) if (src / rel).is_file()}  # a backup from before templates were recorded
    files: dict[str, bytes | None] = {rel: None for rel in now} | {rel: (src / rel).read_bytes() for rel in old}
    known = {**(manifest.read(brain).get("files") or {}), **manifest.templates(brain)}
    keep = []
    for rel, new in sorted(files.items()):
        dst = brain / rel
        if rel in STATE or not dst.is_file():
            continue
        have = dst.read_bytes()
        if rel == userBlock.FILE and new is not None:
            files[rel] = new = userBlock.merge(new, have)
            if userBlock.user(have) and userBlock.user(have) != userBlock.user(new):  # the old file has no block for them
                keep.append(rel)
                continue
        if new != have and manifest.digest(rel, have) != known.get(rel):
            if rel.startswith("templates/"):  # the user's own template now
                del files[rel]
            else:
                keep.append(rel)
    for copy in manifest.keep(brain, keep):
        print(f"note: your version of {copy.split('/', 2)[2]} is in {copy}")
    for rel, new in sorted(files.items(), key=lambda f: (f[0] in STATE, f[0])):  # version.txt and the manifest last
        dst = brain / rel
        if new is None:
            dst.unlink(missing_ok=True)
        elif not dst.is_file() or dst.read_bytes() != new:
            fsUtil.atomicWrite(dst, new, root=brain)
    tidy(brain)
