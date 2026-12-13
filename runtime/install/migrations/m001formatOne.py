"""Migration 0 -> 1: the 0.3 layout (daily/, projects/<p>/README.md) to format 1 (docs/brainFormat.md).

- daily/<d>.md: plan sections (## Plan, ## Todo, ## Tasks) go to plans/<d>.md, everything else (notes, sessions)
  to diary/<d>.md. Unchecked `- [ ]` items outside a plan section stay in the diary and are also copied to
  plans/<d>.md ## Plan. Text already in the target is not added again; an existing target keeps its text.
  Afterwards daily/ (only dated files and .gitkeep left) goes to trash/; other files in it stay (reported).
- projects/<p>/README.md -> projects/<p>/<p>.md (if <p>.md exists: both stay, reported).
- New folders and seed files (never over a user file), .ignore gets inbox/.raw/, Obsidian daily notes -> plans/,
  memory headers renewed only where they are exactly an old template text, templates/daily.md trashed only if
  it is exactly an old template.
Texts are frozen here (the brain has no template/ folder, and a migration must not change with later templates).
"""

import json
import re
from pathlib import Path

from core import fsUtil
from install.migrate import Change

FROM, TO = 0, 1
TITLE = "0.3 layout -> format 1 (daily/ -> plans/ + diary/, projects/<p>/README.md -> <p>.md)"

DAY = re.compile(r"^\d{4}-\d{2}-\d{2}\.md$")
PLAN_HEADINGS = {"plan", "plans", "todo", "to do", "tasks"}
OPEN_ITEM = re.compile(r"^\s*[-*] \[ \]\s*(\S.*)$")
FENCE = re.compile(r"^\s*(```|~~~)")

FOLDERS = ["plans", "diary", "attachments", "inbox/.raw"]  # get a .gitkeep when missing
SEEDS = {
    "memory/soul.md": "# Soul\n\nYour character toward the user, at most ~600 characters; change it only when the user says so.\n",
    "memory/journal.md": "# Journal\n\nWritten only by the brain-dream skill. Entries oldest first: `## YYYY-MM-DD - YYYY-MM-DD`.\n",
    "knowledge/index.md": "# Knowledge\n\nOne line per concept note: `- [[noteName]]: what it is`.\n",
    "templates/plans.md": "# {{date:YYYY-MM-DD}}\n\n## Plan\n- [ ]\n\n## Notes\n",
    "templates/diary.md": "# {{date:YYYY-MM-DD}}\n\n## Done\n\n## Notes\n",
}
IGNORE_LINE = "inbox/.raw/"
OBSIDIAN = {"folder": "plans", "template": "templates/plans"}  # .obsidian/daily-notes.json
OLD_DAILY_TEMPLATES = ["# {{date:YYYY-MM-DD}}\n\n## Plan\n- [ ]\n\n## Notes\n", "# YYYY-MM-DD\n\n## Plan\n- [ ]\n\n## Notes\n"]
# memory file: (new header, old headers shipped by earlier templates, newest first)
HEADERS = {
    "rules.md": ("# Rules\n\nOne line each: `- rule. Why: reason.` (repeated: ` [permanent]`). At most 35.\n",
                 ["# Rules\n\nLasting rules from user corrections. One line each.\n"]),
    "threads.md": ("# Open Threads\n\n`### <topic>`, `Status: <state> (YYYY-MM-DD)`, `Next step: <step>`. "
                   "Done: move under `## Closed`.\n",
                   ["# Open Threads\n\nUnfinished topics. Remove when done.\n"]),
    "lastSession.md": ("# Last Sessions\n\nNewest card first, right below this line (format: AGENTS.md). Older days and "
                       "anything over 3000 chars move to diary/ by themselves (`brain cards --preview`).\n", [
        "# Last Sessions\n\nNewest card first, right below this line (format: AGENTS.md). Past 5, the oldest move to "
        "diary/ by themselves.\n",
        "# Last Sessions\n\nNewest card first, right below this line. Past 5, the oldest move to diary/ by themselves. "
        "Card: `## YYYY-MM-DD HH:mm · topic`, then `- done:` and `- next:` lines.\n",
        "# Last Sessions\n\nNewest card first, right below this line. Past 5, the oldest move to daily/ by themselves. "
        "Card: `## YYYY-MM-DD HH:mm · topic`, then `- done:` and `- next:` lines.\n",
        "# Last Sessions\n\nNewest card first, right below this line; keep 5. Card: `## YYYY-MM-DD HH:mm · topic`, "
        "then `- done:` and `- next:` lines.\n",
        "# Last Sessions\n\nNewest first, keep 5. Card format:\n\n## YYYY-MM-DD HH:mm · topic\n- done:\n- next:\n",
    ]),
}


def read(f: Path) -> str:
    return fsUtil.readText(f).replace("\r\n", "\n")


def split(text: str) -> tuple[str, list[tuple[str, str]]]:
    """(text before the first `## ` heading, [(heading line, body)]); headings inside code blocks do not count."""
    head, secs, fenced = [], [], False
    for line in text.split("\n"):
        if FENCE.match(line):
            fenced = not fenced
        if not fenced and line.startswith("## "):
            secs.append((line.rstrip(), []))
        elif secs:
            secs[-1][1].append(line)
        else:
            head.append(line)
    return "\n".join(head), [(h, "\n".join(b)) for h, b in secs]


def isPlan(heading: str) -> bool:
    return heading[3:].strip().strip(":").lower() in PLAN_HEADINGS


def hasText(body: str) -> bool:
    """False for an empty section or only empty `- [ ]` lines (the old template)."""
    return any(line.strip() and not re.fullmatch(r"\s*[-*] \[ \]\s*", line) for line in body.split("\n"))


def addSection(text: str, heading: str | None, block: str) -> str:
    """Add block under heading (at the end of that section; a new section at the end of text if missing).
    heading None: right below the `# ` title line. Nothing is added if the block is already in text."""
    block = block.strip("\n")
    if not block.strip() or block in text:
        return text
    lines = text.rstrip("\n").split("\n")
    if heading is None:
        at = 1 if lines and lines[0].startswith("# ") else 0
        return "\n".join(lines[:at] + ["", block] + lines[at:]).rstrip("\n") + "\n"
    if heading not in lines:
        return "\n".join(lines) + f"\n\n{heading}\n{block}\n"
    start = lines.index(heading)
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    gap = [""] if end < len(lines) and lines[end].strip() else []
    return "\n".join(lines[:end] + [block] + gap + lines[end:]).rstrip("\n") + "\n"


def splitDay(day: str, text: str, plans: str | None, diary: str | None) -> tuple[str | None, str | None]:
    """New content of plans/<day>.md and diary/<day>.md (None: no file needed)."""
    head, secs = split(text)
    title = f"# {day}"
    headLines = head.split("\n")
    first = next((i for i, line in enumerate(headLines) if line.strip()), None)
    if first is not None and headLines[first].strip() == title:
        head = "\n".join(headLines[first + 1:])
    planSecs = [(h, b) for h, b in secs if isPlan(h) and hasText(b)]
    restSecs = [(h, b) for h, b in secs if not isPlan(h) and b.strip()]
    newPlans = plans if plans is not None else f"{title}\n"
    for h, b in planSecs:
        newPlans = addSection(newPlans, h, b)
    rest = head + "\n" + "\n".join(b for _, b in restSecs)
    have = {line.strip() for line in newPlans.split("\n")}
    copied = [line.strip() for line in rest.split("\n") if OPEN_ITEM.match(line) and line.strip() not in have]
    if copied:  # unsure what they are: they stay in the diary too
        newPlans = addSection(newPlans, "## Plan", "\n".join(dict.fromkeys(copied)))
    newDiary = diary if diary is not None else f"{title}\n"
    newDiary = addSection(newDiary, None, head)
    for h, b in restSecs:
        newDiary = addSection(newDiary, h, b)
    return (newPlans if newPlans != f"{title}\n" else None), (newDiary if newDiary != f"{title}\n" else None)


def planDaily(brain: Path) -> list[Change]:
    folder = brain / "daily"
    if not folder.is_dir():
        return []
    out, done, other = [], [], []
    for f in sorted(folder.iterdir()):
        if f.is_file() and DAY.match(f.name):
            day = f.stem
            pf, df = brain / "plans" / f.name, brain / "diary" / f.name
            plans, diary = splitDay(day, read(f), read(pf) if pf.is_file() else None, read(df) if df.is_file() else None)
            for rel, new, old in ((f"plans/{f.name}", plans, pf), (f"diary/{f.name}", diary, df)):
                if new is not None and (not old.is_file() or read(old) != new):
                    out.append(Change("write", rel, new, why=f"from daily/{f.name}"))
            done.append(f)
        elif f.name != ".gitkeep":
            other.append(f)
    if not other:
        out.append(Change("trash", "daily", why=f"{len(done)} day files split into plans/ and diary/" if done else "empty"))
    else:
        out += [Change("trash", f"daily/{f.name}", why="split into plans/ and diary/") for f in done]
        out += [Change("note", f"daily/{f.name}", why="not a YYYY-MM-DD.md day file; move it yourself") for f in other]
    return out


def planProjects(brain: Path) -> list[Change]:
    root = brain / "projects"
    out = []
    for p in sorted(d for d in root.iterdir() if d.is_dir()) if root.is_dir() else []:
        if not (p / "README.md").is_file():
            continue
        if (p / f"{p.name}.md").exists():
            out.append(Change("note", f"projects/{p.name}/README.md",
                              why=f"projects/{p.name}/{p.name}.md exists too; merge them by hand"))
        else:
            out.append(Change("move", f"projects/{p.name}/README.md", dst=f"projects/{p.name}/{p.name}.md",
                              why="project note"))
    return out


def planHeaders(brain: Path) -> list[Change]:
    out = []
    for name, (new, olds) in HEADERS.items():
        f = brain / "memory" / name
        if not f.is_file():
            continue
        text = read(f)
        old = next((o for o in olds if text == o or text.startswith(o) or text == o.rstrip("\n")), None)
        if old is None:
            continue
        body = text[len(old):]
        if name == "threads.md" and not re.search(r"^## Closed\s*$", body, re.M):
            body = body.rstrip("\n") + ("\n" if body.strip() else "") + "\n## Closed\n"
        out.append(Change("write", f"memory/{name}", new + body, why="header was the old template text"))
    return out


def planSetup(brain: Path) -> list[Change]:
    out = []
    for rel in FOLDERS:
        if not (brain / rel).is_dir():
            out.append(Change("write", f"{rel}/.gitkeep", "", why="new folder"))
    for rel, text in SEEDS.items():
        if not (brain / rel).exists():
            out.append(Change("write", rel, text, why="new file"))
    ignore = brain / ".ignore"
    have = read(ignore) if ignore.is_file() else ""
    if IGNORE_LINE not in have.split():
        out.append(Change("write", ".ignore", have + ("\n" if have and not have.endswith("\n") else "") + IGNORE_LINE + "\n",
                          why=f"+ {IGNORE_LINE}"))
    settings = brain / ".obsidian" / "daily-notes.json"
    if settings.parent.is_dir():
        try:
            data = json.loads(read(settings) or "{}") if settings.is_file() else {}
        except ValueError:
            data = None
        if not isinstance(data, dict):
            out.append(Change("note", ".obsidian/daily-notes.json", why="not valid JSON; set the folder to plans by hand"))
        elif any(data.get(k) != v for k, v in OBSIDIAN.items()):
            out.append(Change("write", ".obsidian/daily-notes.json", json.dumps({**data, **OBSIDIAN}, indent=2) + "\n",
                              why="today's note opens plans/<today>.md"))
    old = brain / "templates" / "daily.md"
    if old.is_file():
        if read(old) in OLD_DAILY_TEMPLATES:
            out.append(Change("trash", "templates/daily.md", why="old template, replaced by templates/plans.md"))
        else:
            out.append(Change("note", "templates/daily.md", why="changed by you; templates/plans.md is used now"))
    return out


def plan(brain: Path) -> list[Change]:
    """Every change this step would make now, in order; only reads. [] (or only notes) when done."""
    return planSetup(brain) + planDaily(brain) + planProjects(brain) + planHeaders(brain)
