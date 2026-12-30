"""File names of the brain's many-copy notes (Lye, 2026-12-21 and 2026-12-22): the kind first, then the date.

  plans/plan-YYYY-MM-DD.md, diary/diary-YYYY-MM-DD.md,
  lastSessions/session-YYYY-MM-DD-HHmm-<agent>-<session8>.md, later diary/diary-YYYY-MM-DD-HHmm-<agent>-<session8>.md (memory/cards.py),
  notes/note-<made>.md, private/private-<made>.md, tasks/task-<made>.md (also projects/<p>/task-<made>.md),
  inbox/capture-<made>.md (its raw text: inbox/.raw/ with the same name).
made: the day it was made, YYYY-MM-DD; when that name is used already, with the time: YYYY-MM-DD-HHmm (then -2, -3).
Single files with their own name (memory/profile.md, project notes <p>.md, knowledge/index.md ...) and the user's
older notes keep their names. The file name is what a note is called on every screen, and it never changes: a
note has no other title. Only a task has one of its own (the first `# ` line: what to do).
"""

import os
import re
from datetime import datetime
from pathlib import Path

from core import fsUtil

DAY_KINDS = {"plans": "plan", "diary": "diary"}  # folder -> kind of its day notes
SESSION = "session"
DAY_FILE = re.compile(r"^(plan|diary)-(\d{4}-\d{2}-\d{2})\.md$")
CONFLICT_COPY = re.compile(r"\.conflict-[A-Za-z0-9]+-\d{4}-\d{2}-\d{2}(?:-\d+)?(\.\w+)?$")  # as sync/tree.py copy() names it
MOVED_CARD = re.compile(r"^diary-\d{4}-\d{2}-\d{2}-\d{4}-[a-z]+-[0-9A-Za-z_]{1,8}(?:-\d+)?\.md$")
MADE_NAME = re.compile(r"^(?:note|private|task|capture)-\d{4}-\d{2}-\d{2}(?:-\d+){0,3}\.md$|" + MOVED_CARD.pattern)  # says only when (a card: also whose)


CARD_FILE = re.compile(r"(?m)^(?:file:[ \t]*(\S.*?)|- !?\[\[([^\]\n]+)\]\] \(from `.*)[ \t]*\r?$")
CARD_BYTES = 16384  # enough of an inbox card for its fields, its text and the files named below it


COPY_CUT = 120  # characters a conflict copy keeps of a very long name


def copyOf(rel: str) -> str | None:
    """The note a conflict copy belongs to (None: rel is no conflict copy, or its name was too long and was cut). While that note is there, the copy waits for the
    user to compare the two and is no note of its own; when it is gone, the copy is the note (brain doctor --fix names it so)."""
    m = CONFLICT_COPY.search(rel)
    return rel[:m.start()] + (m[1] or "") if m and len(rel[:m.start()].rpartition("/")[2]) != COPY_CUT else None


def cardFiles(text: str) -> list[str]:
    """The captured files an inbox card names (they lie next to it): a captured .md and its card are one."""
    return [a or b for a, b in CARD_FILE.findall(text)]


def dayName(folder: str, day: str) -> str:
    """plan-2026-12-22.md for ("plans", "2026-12-22")."""
    return f"{DAY_KINDS[folder]}-{day}.md"


def dayRel(folder: str, day: str) -> str:
    """plans/plan-2026-12-22.md."""
    return f"{folder}/{dayName(folder, day)}"


def dayPath(brain: Path, folder: str, day: str) -> Path:
    return Path(brain) / folder / dayName(folder, day)


def dayOf(name: str, folder: str | None = None) -> str | None:
    """The date of a day note's file name (plan-2026-12-22.md -> 2026-12-22), or None. With folder: only that
    folder's kind."""
    m = DAY_FILE.match(name)
    if not m or (folder and DAY_KINDS.get(folder) != m.group(1)):
        return None
    return m.group(2)


def dayLink(folder: str, day: str) -> str:
    """The wiki link of a day note: [[plans/plan-2026-12-22]]."""
    return f"[[{folder}/{DAY_KINDS[folder]}-{day}]]"


def kindFor(rel_folder: str) -> str:
    """The kind of a new note in this folder: private (anywhere under private/), task (tasks/), else note."""
    parts = [p for p in rel_folder.replace("\\", "/").split("/") if p]
    if "private" in (p.lower() for p in parts):
        return "private"
    if parts[:1] == ["tasks"]:
        return "task"
    return "note"


def used(brain: Path) -> set[str]:
    """The file names (small letters) that are taken in the brain, in any folder (not in the trash): a [[link]] must mean one
    note. Also those sync has seen last: a new note that takes the name of one just gone would look like an edit of it."""
    found = set()
    for _, dirs, files in os.walk(brain):
        found.update(f.lower() for f in files)
        dirs[:] = [d for d in dirs if d == ".raw" or d != "trash" and not d.startswith(".")]
    if (Path(brain) / ".git").is_dir():
        from sync import git  # noqa: PLC0415
        try:
            found.update(rel.rpartition("/")[2].lower() for rel in git.names(git.run(brain, "ls-files", "-z", timeout=10).stdout)
                         if not rel.startswith("trash/"))
        except git.GitError:
            pass
    return found


def fresh(folder: Path, kind: str, brain: Path, made: datetime | None = None, taken=()) -> Path:
    """A new, unused folder/<kind>-<made>.md (taken: names that count as used too). Only a name: hold a lock until
    the file is written, or claim() it."""
    made = made or datetime.now()
    day = f"{kind}-{made:%Y-%m-%d}"
    timed = f"{day}-{made:%H%M}"
    n, there = 1, used(brain)
    while True:
        name = (day if n == 1 else timed if n == 2 else f"{timed}-{n - 1}") + ".md"
        if name not in taken and name not in there and not (Path(folder) / name).exists():
            return Path(folder) / name
        n += 1


def writeNew(folder: Path, kind: str, brain: Path, text: str, before, made: datetime | None = None) -> Path:
    """text as a new note with a fresh() name; never over a note that sync put there in the meantime. before(path): called
    right before it is written (the undo record)."""
    Path(folder).mkdir(parents=True, exist_ok=True)
    while True:
        path = fresh(folder, kind, brain, made)
        before(path)
        try:
            fsUtil.atomicWrite(path, text, root=brain, expect=None)
            return path
        except fsUtil.Changed:
            continue


def claim(folder: Path, kind: str, brain: Path) -> Path:
    """fresh(), with the empty file made at once: two writers at the same moment never get the same name."""
    while True:
        path = fresh(folder, kind, brain)
        fsUtil.check(path, Path(brain))  # not through a link leading out of the brain
        try:
            path.touch(exist_ok=False)
            return path
        except FileExistsError:
            continue
