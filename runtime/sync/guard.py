"""The brake against losing notes (user, 2026-12-22): sync never carries on a deletion nobody asked for. Deleting in the
brain means trash/; a note that is simply gone (a program's mistake, a half-restored folder, `rm`) is something else:
  up to FEW notes   a copy of each goes to trash/<time>-deleted/ and a warning says so; sync goes on
  more              the turn stops and says how to go on; nothing is sent or taken until then (also when another machine
                    sends such a deletion): `brain sync now restore` puts them back, `brain sync now deleted` lets them go
A note that was emptied (nothing or only NUL bytes left, as after a power cut) gets its copy in the trash too.
Moved, renamed and merged notes are not gone: the same content or most of the user's lines (own) are somewhere else. Neither are notes
that went to the trash and were deleted there: sync tells the other machines (note, trashedBetween).
"""

import json
import re
import time
from datetime import datetime
from pathlib import Path

from core import fsUtil
from core.sections import cutBlocks
from sync import git, tree

FEW = 10
EMPTIED = "emptied.json"     # in .git/brain/
MARK = "trash emptied: "     # a line of a commit message
FREE = ("trash", "lastSessions")  # emptied by the user; archived into diary/ by brain (memory/cards.py)


class Vanished(tree.GitError):
    """Too many notes are gone at once."""


def guarded(path: str) -> bool:
    top = path.split("/", 1)
    return len(top) == 2 and not top[0].startswith(".") and top[0] not in FREE and not path.endswith("/.gitkeep")


def lost(brain: Path, before: tree.Tree, after: tree.Tree, trashed: set[str] = frozenset()) -> list[str]:
    """Guarded files of before whose content is nowhere in after. trashed: paths that went through trash/ and are gone from
    there too."""
    gone = [p for p in before if p not in after and guarded(p) and p not in trashed]
    if not gone:
        return []
    contents = {sha for _, sha in after.values()}
    new = [p for p in after if p not in before]
    inTrash = {p.split("/", 2)[2] for p in new if p.startswith("trash/") and p.count("/") > 1}
    gone = [p for p in gone if before[p][1] not in contents and p not in inTrash]
    new = [p for p in new if p.lower().endswith(".md")]
    if not gone or not new:
        return gone
    texts = tree.blobs(brain, [before[p][1] for p in gone] + [after[p][1] for p in new])
    holds = {}  # line -> the new notes that have it
    for n, p in enumerate(new):
        for line in own(texts[after[p][1]]):
            holds.setdefault(line, []).append(n)
    return [p for p in gone if not kept(own(texts[before[p][1]]), holds)]


def kept(old: set[str], holds: dict[str, list[int]]) -> bool:
    """One new note has at least half of the lines."""
    found: dict[int, int] = {}
    for line in old:
        for n in holds.get(line, ()):
            found[n] = found.get(n, 0) + 1
    return bool(old) and 2 * max(found.values(), default=0) >= len(old)


FRAME = re.compile(r"\A\ufeff?---\n.*?\n---\n|<!--.*?-->|^#{2,6} [^\n]*$", re.S | re.M)


def own(text: bytes) -> set[str]:
    """The lines somebody wrote: not what all notes of a kind share (the frontmatter, brain's blocks, the template's comments
    and headings), or one new task would stand for every task that is gone."""
    body = cutBlocks(text.decode("utf-8", "replace").replace("\r\n", "\n"))[0]
    return {x.strip() for x in FRAME.sub("", body).split("\n") if x.strip()}


# ---------- emptied from the trash ----------

def record(brain: Path) -> dict[str, float]:
    try:
        data = json.loads((tree.home(brain) / EMPTIED).read_text(encoding="utf-8"))
        return {p: float(t) for p, t in data.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def noteEmptied(brain: Path, rels: list[str]) -> None:
    """The user deleted these from trash/ for good. Sync may not have seen them in the trash at all; it sends the list with its
    next commit (note), so that no machine takes them for lost."""
    if rels and tree.home(brain).is_dir():
        fsUtil.atomicWrite(tree.home(brain) / EMPTIED, json.dumps({**record(brain), **dict.fromkeys(rels, time.time())}))


def note(brain: Path, before: tree.Tree, after: tree.Tree) -> str:
    """For the commit message: what of before went through the trash and is gone."""
    rels = [p for p in record(brain) if p in before and p not in after]
    return f"\n\n{MARK}{json.dumps(sorted(rels))}\n" if rels else ""


def sent(brain: Path, commit: str) -> None:
    """This commit is on the remote: what it said is not needed any more. A path it still has went a moment later."""
    if old := record(brain):
        there = tree.ls(brain, commit)
        now = {p: t for p, t in old.items() if p in there and time.time() - t < 86400}
        if now:
            fsUtil.atomicWrite(tree.home(brain) / EMPTIED, json.dumps(now))
        else:
            (tree.home(brain) / EMPTIED).unlink(missing_ok=True)


def trashedBetween(brain: Path, base: str | None, end: str) -> set[str]:
    """Paths that were in trash/ in one of these commits, or that their messages name (note)."""
    span = f"{base}..{end}" if base else end
    names = git.names(git.run(brain, "log", "--no-renames", "--name-only", "-z", "--format=", span, "--", "trash/").stdout)
    out = {x.strip("\n").split("/", 2)[2] for x in names if x.count("/") > 1}
    for line in git.text(brain, "log", "--format=%B", f"--grep=^{MARK}", span).splitlines():
        if line.startswith(MARK):
            try:
                out |= {x for x in json.loads(line[len(MARK):]) if isinstance(x, str)}
            except (ValueError, TypeError):
                continue
    return out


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
