"""File names of the brain's many-copy notes (Lye, 2026-12-21): the kind first, then a date or an id.

  plans/plan-YYYY-MM-DD.md, diary/diary-YYYY-MM-DD.md,
  lastSessions/session-YYYY-MM-DD-HHmm-<agent>-<session8>.md,
  notes/note-<id>.md, private/private-<id>.md, tasks/task-<id>.md (also projects/<p>/task-<id>.md).
id: ID_LEN random lowercase letters and digits. The title lives in the text (first `# ` line, else the first line),
so a name never changes and links never break. Single files with their own name (memory/profile.md, project notes
<p>.md, knowledge/index.md ...) and the user's older notes keep their names.
"""

import re
import secrets
from pathlib import Path

ID_LEN = 8
ID_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"
DAY_KINDS = {"plans": "plan", "diary": "diary"}  # folder -> kind of its day notes
SESSION = "session"
DAY_FILE = re.compile(r"^(plan|diary)-(\d{4}-\d{2}-\d{2})\.md$")
OLD_DAY_FILE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.md$")  # before 0.15.0
ID_NAME = re.compile(r"^(note|private|task)-[a-z0-9]{%d}\.md$" % ID_LEN)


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


def newId() -> str:
    return "".join(secrets.choice(ID_CHARS) for _ in range(ID_LEN))


def kindFor(rel_folder: str) -> str:
    """The kind of a new note in this folder: private (anywhere under private/), task (tasks/), else note."""
    parts = [p for p in rel_folder.replace("\\", "/").split("/") if p]
    if "private" in parts:
        return "private"
    if parts[:1] == ["tasks"]:
        return "task"
    return "note"


def fresh(folder: Path, kind: str, taken=None) -> Path:
    """A new, unused folder/<kind>-<id>.md (taken(path) -> bool: also counts as used)."""
    for _ in range(100):
        path = Path(folder) / f"{kind}-{newId()}.md"
        if not path.exists() and not (taken and taken(path)):
            return path
    raise RuntimeError("no free name")  # 36^8 names: never in practice
