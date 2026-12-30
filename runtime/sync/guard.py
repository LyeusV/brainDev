"""The brake against losing notes (user, 2026-12-22): sync never carries on a deletion nobody asked for. Deleting in the
brain means trash/; a note that is simply gone (a program's mistake, a half-restored folder, `rm`) is something else:
  up to FEW notes   a copy of each goes to trash/<time>-deleted/ and a warning says so; sync goes on
  more              the turn stops and says how to go on; nothing is sent or taken until then (also when another machine
                    sends such a deletion): `brain sync now restore` puts them back, `brain sync now deleted` lets them go
A note that was emptied (nothing or only NUL bytes left, as after a power cut) counts the same.
Moved, renamed and merged notes are not gone (lost). Neither are notes
that went to the trash and were deleted there: sync tells the other machines (note, trashedBetween).
"""

import json
import re
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from core import fsUtil, names
from core.sections import ownLines
from sync import git, tree

FEW = 10
EMPTIED = "emptied.json"     # in .git/brain/
TEXTS = (".md", ".txt", ".csv", ".json", ".yml", ".yaml", ".log", ".ini", ".toml")
BLANK = b"\0 \r\n\t"
MARK = "trash emptied: "     # a line of a commit message
FREE = ("trash", "lastSessions")  # emptied by the user; archived into diary/ by brain (memory/cards.py)
OWN = ("agents.md", "claude.md", "settings.json")  # brain's files in its top folder; anything else there is a note (Obsidian's Untitled.md)
REPLACED = re.compile(r"trash/[^/]*-replaced(?:-\d+)?/")  # versions brain undo put away (undo/journal.py): the note itself lives on


class Vanished(tree.GitError):
    """Too many notes are gone at once."""


def guarded(path: str) -> bool:
    top = path.split("/", 1)
    return not top[0].startswith(".") and not path.endswith("/.gitkeep") and (top[0] not in FREE if len(top) == 2 else path.lower() not in OWN)


def madeName(path: str) -> str:
    """The name brain gave this note, or "". A long capture's raw text has its card's name: they are two files."""
    name = path.rpartition("/")[2]
    return ".raw/" * ("/.raw/" in path) + name if names.MADE_NAME.match(name) else ""


def went(path: str) -> str:
    """The place in the brain of a file in trash/, or ""."""
    return path.split("/", 2)[2] if path.startswith("trash/") and path.count("/") > 1 and not REPLACED.match(path) else ""


def lost(brain: Path, before: tree.Tree, after: tree.Tree, trashed: set[str] = frozenset()) -> list[str]:
    """Guarded files of before that are nowhere in after. trashed: paths that went through trash/ and are gone from there too.
    A file is somewhere else when a new one has its content or its name, if brain made that name (no two notes have the same:
    core/names.py; one new file stands for one), or at least half of the lines that only this note had (ownLines, onlyHere).
    A file in trash/ stands only for the note it was; one that was there before, or a version of a living note (REPLACED), for none."""
    new = [p for p in after if p not in before and not REPLACED.match(p)]
    inTrash = {went(p) for p in new}
    new = [p for p in new if went(p) not in before]
    contents = {after[p][1] for p in after if not p.startswith("trash/")} | {after[p][1] for p in new}
    gone = [p for p in before if p not in after and guarded(p) and p not in trashed and p not in inTrash
            and before[p][1] not in contents]
    moved, left = Counter(madeName(p) for p in new), Counter(madeName(p) for p in gone)
    gone = [p for p in gone if not (madeName(p) and left[madeName(p)] <= moved[madeName(p)])]
    new = [p for p in new if p.lower().endswith(".md")]
    films = [p for p in gone if not p.lower().endswith(TEXTS)]  # no lines to find again, and maybe 95 MB each
    gone = [p for p in gone if p not in films]
    if not gone or not new:
        return films + gone
    notes = [p for p in before if p.lower().endswith(".md") and not p.startswith("trash/")]
    texts = tree.blobs(brain, [before[p][1] for p in {*gone, *notes}] + [after[p][1] for p in new])
    there = [ownLines(texts[after[p][1]]) for p in new]
    count = Counter(line for p in notes for line in ownLines(texts[before[p][1]]))

    def kept(p: str) -> bool:
        onlyHere = {line for line in ownLines(texts[before[p][1]]) if count[line] < 2}
        return bool(onlyHere) and any(2 * len(onlyHere & lines) >= len(onlyHere) for lines in there)
    return films + [p for p in gone if not kept(p)]


# ---------- emptied from the trash ----------

def record(brain: Path) -> dict[str, float]:
    try:
        data = json.loads((tree.home(brain) / EMPTIED).read_text(encoding="utf-8"))
        return {p: float(t) for p, t in data.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def noteEmptied(brain: Path, rels: list[str]) -> None:
    """The user deleted these from trash/ for good. Sync may not have seen them in the trash at all; it sends the list with its
    next commit (note), so that no machine takes them for lost. A note that lives (only an old version of it went) is not one."""
    rels = [r for r in rels if not (Path(brain) / r).exists()]
    if rels and tree.home(brain).is_dir():
        fsUtil.atomicWrite(tree.home(brain) / EMPTIED, json.dumps({**record(brain), **dict.fromkeys(rels, time.time())}))


def note(brain: Path, before: tree.Tree, after: tree.Tree) -> str:
    """For the commit message: what of before went through the trash and is gone."""
    rels = [p for p in record(brain) if p in before and p not in after]
    return f"\n\n{MARK}{json.dumps(sorted(rels))}\n" if rels else ""


def sent(brain: Path, commit: str) -> None:
    """This commit is on the remote: what it said is not needed any more. A path it still has went a moment later."""
    if record(brain):
        there = tree.ls(brain, commit)
        now = {p: t for p, t in record(brain).items() if p in there and time.time() - t < 86400 and not (Path(brain) / p).exists()}
        if now:
            fsUtil.atomicWrite(tree.home(brain) / EMPTIED, json.dumps(now))
        else:
            (tree.home(brain) / EMPTIED).unlink(missing_ok=True)


def trashedBetween(brain: Path, base: str | None, end: str) -> set[str]:
    """Paths that were in trash/ in one of these commits, or that their messages name (note)."""
    span = f"{base}..{end}" if base else end
    paths = git.names(git.run(brain, "log", "--no-renames", "--diff-filter=A", "--name-only", "-z", "--format=", span, "--", "trash/").stdout)
    out = {went(x.strip("\n")) for x in paths} - {""}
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
                    if not f.read(4096).strip(BLANK) and not f.read().strip(BLANK) and tree.blob(brain, before[p][1]).strip(BLANK):
                        out.append(p)
            except OSError:
                continue
    return out


def emptiedThere(brain: Path, before: tree.Tree, after: tree.Tree) -> list[str]:
    """The same for the notes of another machine's tree."""
    changed = [p for p, (_, sha) in after.items() if p in before and before[p][1] != sha and p.lower().endswith(".md") and guarded(p)]
    new = tree.blobs(brain, [after[p][1] for p in changed]) if changed else {}
    empty = [p for p in changed if not new[after[p][1]].strip(BLANK)]
    old = tree.blobs(brain, [before[p][1] for p in empty]) if empty else {}
    return [p for p in empty if old[before[p][1]].strip(BLANK)]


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
    named = dict.fromkeys(fsUtil.inWords(p) for p in sorted(paths))
    return Vanished(f"{len(paths)} notes are gone or empty {where} and are not in trash/ ({', '.join(list(named)[:3])} ...); sync stopped. "
                    "Put them back: brain sync now restore. It was on purpose: brain sync now deleted (copies go to trash/)")


def report(kept: list[str], emptied: bool = False) -> dict:
    return {"time": time.time(), "copies": kept, "emptied": emptied}
