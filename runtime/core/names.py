"""File names of the brain's many-copy notes (Lye, 2026-12-21): the kind first, then a date or an id.

  plans/plan-YYYY-MM-DD.md, diary/diary-YYYY-MM-DD.md,
  lastSessions/session-YYYY-MM-DD-HHmm-<agent>-<session8>.md,
  notes/note-<id>.md, private/private-<id>.md, tasks/task-<id>.md (also projects/<p>/task-<id>.md),
  inbox/capture-<id>.md (its raw text: inbox/.raw/ with the same name).
id: ID_LEN random lowercase letters and digits. Single files with their own name (memory/profile.md, project notes
<p>.md, knowledge/index.md ...) and the user's older notes keep their names.
The title everywhere (title()): a name that says something is the title itself (plan-2026-12-22, threads, tryMobile);
only an id name shows the title written in the note (frontmatter `title:`, else its first `# ` line), and without
one the name again. Never the first line of text: that is content.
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
ID_NAME = re.compile(r"^(note|private|task|capture)-[a-z0-9]{%d}\.md$" % ID_LEN)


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


FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.S)
FENCE = re.compile(r"(?ms)^(```|~~~).*?(?:^\1|\Z)")


def written(text: str) -> str:
    """The title written in a note: frontmatter `title:`, else the first `# ` line (not one inside a code block)."""
    front = FRONT.match(text)
    if front and (m := re.search(r"(?mi)^title:[ \t]*(\S.*?)[ \t]*\r?$", front.group(1))):
        return m.group(1).strip("\"'")
    m = re.search(r"(?m)^#[ \t]+(\S.*?)[ \t]*\r?$", FENCE.sub("", text[front.end():] if front else text))
    return m.group(1) if m else ""


def title(stem: str, text: str) -> str:
    """What a note is called on every screen: its file name, or for an id name the title written in it."""
    return written(text) or stem if ID_NAME.match(f"{stem}.md") else stem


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
