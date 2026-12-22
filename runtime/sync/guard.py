"""The brake against losing notes (user, 2026-12-22): sync never carries on a deletion nobody asked for. Deleting in the
brain means trash/; a note that is simply gone (a program's mistake, a half-restored folder, `rm`) is something else:
  up to FEW notes   a copy of each goes to trash/<time>-deleted/ and a warning says so; sync goes on
  more              the turn stops and says how to go on; nothing is sent or taken until then (also when another machine
                    sends such a deletion): `brain sync now restore` puts them back, `brain sync now deleted` lets them go
A note that was emptied (nothing or only NUL bytes left, as after a power cut) gets its copy in the trash too.
Moved, renamed and merged notes are not gone: the same content or most of the lines are somewhere else.
"""

import time
from datetime import datetime
from pathlib import Path

from core import fsUtil
from sync import tree

FEW = 10
FREE = ("trash", "lastSessions")  # emptied by the user; archived into diary/ by brain (memory/cards.py)


class Vanished(tree.GitError):
    """Too many notes are gone at once."""


def guarded(path: str) -> bool:
    top = path.split("/", 1)
    return len(top) == 2 and not top[0].startswith(".") and top[0] not in FREE and not path.endswith("/.gitkeep")


def lost(brain: Path, before: tree.Tree, after: tree.Tree) -> list[str]:
    """Guarded files of before whose content is nowhere in after."""
    gone = [p for p in before if p not in after and guarded(p)]
    if not gone:
        return []
    contents = {sha for _, sha in after.values()}
    new = [p for p in after if p not in before]
    inTrash = {p.split("/", 2)[2] for p in new if p.startswith("trash/") and p.count("/") > 1}
    gone = [p for p in gone if before[p][1] not in contents and p not in inTrash]
    fresh = [lines(brain, after[p][1]) for p in new if p.lower().endswith(".md")][:200] if gone else []
    return [p for p in gone if not any(mostly(lines(brain, before[p][1]), x) for x in fresh)]


def lines(brain: Path, sha: str) -> set[bytes]:
    return {x.strip() for x in tree.blob(brain, sha).splitlines() if x.strip()}


def mostly(old: set, new: set) -> bool:
    return bool(old) and 2 * len(old & new) >= len(old)


def emptied(brain: Path, before: tree.Tree, after: tree.Tree) -> list[str]:
    """Files that had text and hold nothing any more."""
    out = []
    for p, (_, sha) in after.items():
        if p in before and before[p][1] != sha and guarded(p):
            path = Path(fsUtil.longPath(Path(brain) / p))
            try:
                with open(path, "rb") as f:
                    if not f.read(4096).strip(b"\0 \r\n\t") and not f.read().strip(b"\0 \r\n\t") \
                            and tree.blob(brain, before[p][1]).strip(b"\0 \r\n\t"):
                        out.append(p)
            except OSError:
                continue
    return out


def keepCopies(brain: Path, before: tree.Tree, paths: list[str]) -> list[str]:
    """Their last text to trash/<time>-deleted/<path>. Returns the copies."""
    from trash import trash  # noqa: PLC0415
    stamp = f"{datetime.now():%Y-%m-%d-%H%M}-deleted"
    out = []
    for p in paths:
        dst = trash.freePlace(Path(brain), p, stamp)
        fsUtil.atomicWrite(Path(fsUtil.longPath(dst)), tree.blob(brain, before[p][1]))
        out.append(dst.relative_to(brain).as_posix())
    return out


def putBack(brain: Path, before: tree.Tree, paths: list[str]) -> None:
    for p in paths:
        fsUtil.atomicWrite(Path(fsUtil.longPath(Path(brain) / p)), tree.blob(brain, before[p][1]))


def stop(paths: list[str], where: str) -> Vanished:
    return Vanished(f"{len(paths)} notes are gone {where} and are not in trash/ ({', '.join(sorted(paths)[:3])} ...); sync stopped. "
                    "Put them back: brain sync now restore. It was on purpose: brain sync now deleted (copies go to trash/)")


def report(kept: list[str], emptied: bool = False) -> dict:
    return {"time": time.time(), "copies": kept, "emptied": emptied}
