"""brain trash / restore: nothing is deleted for good unless the user empties the trash.

  trash/YYYY-MM-DD-HHmm/<old path>   where and when it came from is in the path; no list file
"""

import shutil
import sys
from datetime import datetime
from pathlib import Path

from core import fsUtil

TRASH = "trash"


def move(brain: Path, paths: list[str]) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    for raw in paths:
        here = Path.cwd() / raw  # relative paths: from the current folder, else from the brain
        src = (here if here.exists() else brain / raw).resolve()
        if brain not in src.parents:
            sys.exit(f"error: {raw} is not inside the brain.")
        rel = src.relative_to(brain)
        if rel.parts[0] in (TRASH, "memory") or rel.parts[0].startswith(".") or len(rel.parts) == 1 and rel.suffix == ".md" and rel.stem.isupper():
            sys.exit(f"error: {rel.as_posix()} cannot go to the trash.")
        if not src.exists():
            sys.exit(f"error: {rel.as_posix()} does not exist.")
        dst = brain / TRASH / stamp / rel
        refused(brain, dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        print(f"trashed {rel.as_posix()} -> {dst.relative_to(brain).as_posix()}")


def refused(brain: Path, dst: Path) -> None:
    """Stop if dst is outside the brain (also through a link) or has a bad name."""
    try:
        fsUtil.check(dst, brain)
    except fsUtil.WriteRefused as e:
        sys.exit(f"error: {e}")


def items(brain: Path) -> list[tuple[str, str]]:
    """(stamp, old path) of every trashed file, newest first."""
    root = brain / TRASH
    if not root.is_dir():
        return []
    out = [(d.name, f.relative_to(d).as_posix()) for d in root.iterdir() if d.is_dir()
           for f in d.rglob("*") if f.is_file()]
    return sorted(out, key=lambda x: (x[0], x[1]), reverse=True)


def restore(brain: Path, path: str | None) -> None:
    found = items(brain)
    if not path:
        print("\n".join(f"{stamp}/{rel}" for stamp, rel in found) or "trash is empty")
        return
    path = path.replace("\\", "/").removeprefix(f"{TRASH}/")
    match = [(s, r) for s, r in found if f"{s}/{r}" == path or r == path or f"{s}/{r}".startswith(path + "/")
             or r.startswith(path + "/")]
    if not match:
        sys.exit(f"error: {path} is not in the trash; see brain restore")
    stamp = match[0][0]  # newest
    moved = 0
    for s, rel in match:
        if s != stamp:
            continue
        dst = brain / rel
        if dst.exists():
            print(f"skipped {rel}: a file is already there; not overwritten")
            continue
        refused(brain, dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(brain / TRASH / s / rel), str(dst))
        print(f"restored {rel}")
        moved += 1
    removeEmpty(brain / TRASH)
    if moved < sum(1 for s, _ in match if s == stamp):
        sys.exit(1)


def empty(brain: Path, yes: bool) -> None:
    found = items(brain)
    if not found:
        print("trash is empty")
        return
    if not yes:
        answer = input(f"delete {len(found)} files in trash/ for good? type yes: ")
        if answer.strip().lower() != "yes":
            print("nothing deleted")
            return
    shutil.rmtree(brain / TRASH)
    print(f"deleted {len(found)} files")


def removeEmpty(root: Path) -> None:
    if not root.is_dir():
        return
    for d in sorted((p for p in root.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    if not any(root.iterdir()):
        root.rmdir()
