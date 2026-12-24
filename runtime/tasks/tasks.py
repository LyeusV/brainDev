"""Task notes: one note per bigger task (frontmatter `type: task`), for `brain task`, the web board and session start.

A task note (templates/task.md): frontmatter type, status, owner, due, doneWhen, reviewAt, project; `# title`;
`## Notes`; when done `## Done` with dated proof lines. Small todos stay checkboxes in plans/ and project notes.
Where: projects/<p>/task-<date>.md with --project (the project folder must exist), else tasks/task-<date>.md (core/names.py; older notes keep their names).
Found in tasks/, projects/ and areas/ (not private/); only a file whose first HEAD bytes say `type: task` is read
whole, so session start stays fast.

Statuses: inbox, active, waiting, blocked, done, cancelled (doctor warns on others).
Completion contract: a task with `doneWhen` is closed only with a proof line (what shows doneWhen is met: a commit,
a file, a link, a test result); without doneWhen a proof is optional. Writes take the "tasks" lock, write atomically,
and check the version: a caller that read the note gives its hash, and a note changed since is not overwritten.
"""

import contextlib
import hashlib
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from core import fsUtil, lock, names
from core.sections import appendTo, blockStart, inCode, section
from safety.textClean import fold

STATUSES = ("inbox", "active", "waiting", "blocked", "done", "cancelled")
OPEN = ("inbox", "active", "waiting", "blocked")
LABEL = 40  # characters of a title in the session start line
SOON = 3    # days: a task due by then is in that line too
SKIP = frozenset({".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash", ".raw", "private",
                  "archive", "templates", "node_modules"})
FRONT = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*\r?\n", re.S)
LOCK = "tasks"
WHERE = ("tasks", "projects", "areas")
HEAD = 600
IS_TASK = re.compile(rb"(?m)^type:[ \t]*[\"']?task[\"']?[ \t]*\r?$")


class TaskError(Exception):
    """A user error: message for the user."""


class Changed(TaskError):
    """The note changed since the caller read it."""


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def fields(text: str) -> dict:
    m = FRONT.match(text)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        key, sep, value = line.partition(":")
        if sep and re.fullmatch(r"[A-Za-z]\w*", key.strip()):
            value = value.strip()
            if value[:1] == '"':
                try:
                    value = json.loads(value)
                except ValueError:
                    pass
            elif len(value) > 1 and value[0] == value[-1] == "'":
                value = value[1:-1].replace("''", "'")
            out[key.strip()] = value
    return out


def setFields(text: str, values: dict) -> str:
    """text with these frontmatter keys set (added at the end of the block when missing)."""
    m = FRONT.match(text)
    if not m:
        head = "\n".join(f"{k}: {yaml(v)}" for k, v in values.items())
        return f"---\n{head}\n---\n" + text
    lines = m.group(1).splitlines()
    for key, value in values.items():
        line = f"{key}: {yaml(value)}" if value != "" else f"{key}:"
        for i, old in enumerate(lines):
            if old.split(":", 1)[0].strip() == key:
                lines[i] = line
                break
        else:
            lines.append(line)
    return "---\n" + "\n".join(lines) + "\n---\n" + text[m.end():]


def yaml(value) -> str:
    text = " ".join(str(value).split())
    plain = re.fullmatch(r"[A-Za-z0-9_./(\[][^\n:#]*", text) and text.lower() not in ("true", "false", "null", "yes", "no")
    return text if plain or text == "" else json.dumps(text, ensure_ascii=False)


TITLE = re.compile(r"(?m)^#[ \t]+(.+)$")


def frontEnd(text: str) -> int:
    """Where the note begins under its frontmatter: a `# comment` in that is no title."""
    m = FRONT.match(text)
    return m.end() if m else 0


def title(text: str, rel: str) -> str:
    m = TITLE.search(text, frontEnd(text))
    return m.group(1).strip() if m else Path(rel).stem


def statusOf(value: str) -> str:
    """A status written by hand: `Active`, `'active'`, `active  # now`. One that is none (doctor names it) counts as inbox:
    a task is never in no list."""
    word = re.sub(r"\s+#.*$", "", value).strip(" \t'\"").lower()
    return word if word in STATUSES else "inbox"


def walk(brain: Path):
    found = []
    for top in WHERE:
        if (brain / top).is_dir():
            for path in fsUtil.walkFiles(brain / top, SKIP):
                if fsUtil.isPrivate(path.relative_to(brain).as_posix()):  # Private/: any case
                    continue
                if path.suffix.lower() == ".md":
                    found.append(path)
    there = {path.name for path in found}
    yield from (path for path in found if names.copyOf(path.name) not in there)


def load(brain: Path, path: Path) -> dict | None:
    try:
        with open(path, "rb") as f:
            if not IS_TASK.search(f.read(HEAD)):
                return None
        text = fsUtil.readNote(path).replace("\r\n", "\n")  # as fsUtil.rewrite reads it: the same hash
    except OSError:
        return None
    f = fields(text)
    if f.get("type") != "task":
        return None
    rel = path.relative_to(brain).as_posix()
    project = f.get("project") or (rel.split("/")[1] if rel.startswith("projects/") and rel.count("/") >= 2 else "")
    return {"path": rel, "title": title(text, rel), "status": statusOf(f.get("status", "")), "due": f.get("due", ""),
            "owner": f.get("owner", ""), "doneWhen": f.get("doneWhen", ""), "project": project,
            "done": f.get("done", ""), "description": description(text), "hash": digest(text)}


NOTES = re.compile(r"(?m)^## Notes[ \t]*$")
END = re.compile(r"(?m)^## (?:Done|Notes)[ \t]*$")  # the Notes body ends only here: its own `## ` headings stay in it
COMMENT = re.compile(r"<!--.*?-->", re.S)
MARK = re.compile(r"<!-- brain:\w+ (?:start|end)[^\n]*?-->\n?")


def heading(pattern: re.Pattern, text: str) -> re.Match | None:
    """The first such heading; one in a code fence is an example."""
    code = inCode(text)
    return next((m for m in pattern.finditer(text) if not code(m.start())), None)


def addProof(text: str, line: str) -> str:
    """text with line as the newest under `## Done`."""
    at = section(text, "Done")
    if not at:
        return appendTo(text, "Done", line)
    head = text[at[0]:].split("\n", 1)[0]
    return text[:at[0]] + head + "\n" + line + text[at[0] + len(head) + 1:]


def notesEnd(rest: str) -> int:
    """Where the `## Notes` body ends in rest: at `## Done`, or at a block brain writes (## Related), else at its end."""
    m, block = heading(END, rest), blockStart(rest)
    return min(m.start() if m else len(rest), len(rest) if block is None else block)


def description(text: str) -> str:
    """The task's own text: the body of its `## Notes` section (up to `## Done` or brain's own block), without the template comment."""
    m = heading(NOTES, text)
    if not m:
        return ""
    rest = text[m.end():]
    body = rest[:notesEnd(rest)]
    return COMMENT.sub("", body).strip("\n").rstrip()


def setDescription(text: str, value: str) -> str:
    """text with the `## Notes` body replaced by value (the section is added if missing, before `## Done`). A
    `## Done` or `## Notes` line in value becomes `### `: it would end the section. A comment in the old body, which
    description() does not show, stays under it."""
    value = MARK.sub("", value.replace("\r\n", "\n"))
    code = inCode(value)
    value = END.sub(lambda h: h.group() if code(h.start()) else "#" + h.group(), value).strip("\n").rstrip()
    m = heading(NOTES, text)
    if not m:
        if not value:
            return text
        done = heading(END, text)
        if done:
            return text[:done.start()].rstrip("\n") + f"\n\n## Notes\n{value}\n\n" + text[done.start():]
        return appendTo(text, "Notes", value + "\n")
    rest = text[m.end():]
    if hidden := [c for c in COMMENT.findall(rest[:notesEnd(rest)]) if c not in value]:
        value = "\n\n".join(x for x in (value, "\n".join(hidden)) if x)
    tail = rest[notesEnd(rest):]
    return text[:m.end()] + "\n" + (value + "\n" if value else "") + ("\n" + tail if tail else "")


def all(brain: Path) -> list[dict]:  # noqa: A001 (module function, called as tasks.all)
    out = [t for t in (load(brain, p) for p in walk(brain)) if t]
    rank = {s: i for i, s in enumerate(STATUSES)}
    return sorted(out, key=lambda t: (rank.get(t["status"], 9), t["due"] or "9999", t["title"].lower()))


def find(brain: Path, name: str) -> dict:
    """A task by path, file name, title or a part of these (case and accents ignored), the first of these that finds one; an
    open one before closed ones."""
    found = all(brain)
    if Path(name).is_absolute():
        with contextlib.suppress(ValueError):
            name = Path(name).resolve().relative_to(Path(brain).resolve()).as_posix()
    key = fold(name.replace("\\", "/").strip().removeprefix("./")).removesuffix(".md")
    if not key:
        raise TaskError("give the task (name, path or part of the title)")
    path, stem = (lambda t: fold(t["path"]).removesuffix(".md")), (lambda t: fold(Path(t["path"]).stem))
    for fits in (lambda t: path(t) == key, lambda t: stem(t) == key, lambda t: fold(t["title"]) == key,
                 lambda t: key in fold(t["title"]) or key in stem(t)):
        match = [t for t in found if fits(t)]
        match = [t for t in match if t["status"] in OPEN] or match
        if len(match) == 1:
            return match[0]
        if match:
            raise TaskError(f"several tasks match '{name}': " + ", ".join(t["path"] for t in match[:5]))
    raise TaskError(f"no task matches '{name}' (brain task list)")


def journaled(brain: Path, path: Path) -> None:
    """An agent ran this command (its session id in the environment): keep the file for `brain undo`."""
    try:
        from undo import journal  # noqa: PLC0415
        journal.fromEnvironment(brain, [path.relative_to(brain).as_posix()])
    except Exception:
        pass


def today() -> str:
    return f"{date.today():%Y-%m-%d}"


def checkDue(due: str | None) -> None:
    if due and not isDay(due):
        raise TaskError("due must be a real day, YYYY-MM-DD")


def add(brain: Path, text: str, project: str = "", due: str = "", doneWhen: str = "", status: str = "inbox",
        owner: str = "", notes: str = "") -> str:
    """New task note; returns its rel."""
    text = " ".join(text.split())
    if not text:
        raise TaskError("give the task's title")
    if status not in STATUSES:
        raise TaskError(f"status must be one of {', '.join(STATUSES)}")
    checkDue(due)
    project = projectName(brain, project)
    folder = brain / "projects" / project if project else brain / "tasks"
    template = brain / "templates" / "task.md"
    body = fsUtil.readText(template) if template.is_file() else "---\ntype: task\n---\n# taskName\n\n## Notes\n"
    heading = f"# {text}" + (f"\n\nProject: [[{project}]]" if project else "")
    body, n = re.subn(r"(?m)^#[ \t]+(?:taskName|\{\{title\}\})[ \t]*$", lambda _: heading, body, count=1)
    if not n:  # the user's own template
        at = frontEnd(body)
        body = body[:at] + heading + "\n\n" + body[at:].lstrip("\n")
    body = setFields(body, {"type": "task", "status": status, "owner": owner, "due": due, "doneWhen": doneWhen,
                            **({"project": project} if project else {}), "created": today()})
    if notes.strip():
        body = setDescription(body, notes)
    with lock.held(brain, LOCK):
        path = names.writeNew(folder, "task", brain, body, lambda p: journaled(brain, p))  # tasks/task-<date>.md; the title is in it
    return path.relative_to(brain).as_posix()


def update(brain: Path, rel: str, change, expected: str | None = None) -> dict:
    """change(text) -> text of a task note; expected: the hash the caller read (Changed when it is another version now)."""
    path = brain / rel

    def checked(text: str) -> str:
        if expected and digest(text) != expected:
            raise Changed(f"{rel} changed since it was read; read it again")
        return change(text)
    with lock.held(brain, LOCK):
        try:
            fsUtil.rewrite(path, checked, brain, before=lambda: journaled(brain, path))
        except (FileNotFoundError, fsUtil.Changed):
            raise Changed(f"{rel} was moved, deleted or changed since it was read; read it again") from None
    return load(brain, path)


def move(brain: Path, name: str, status: str, expected: str | None = None, proof: str = "") -> dict:
    if status not in STATUSES:
        raise TaskError(f"status must be one of {', '.join(STATUSES)}")
    t = find(brain, name)
    if status == "done":
        return done(brain, name, proof, expected)
    return update(brain, t["path"], lambda text: setFields(text, {"status": status, **reopened(t)}), expected)


def reopened(t: dict) -> dict:
    """A closed task that is open again was not done on that day."""
    return {"done": ""} if t["done"] else {}


def done(brain: Path, name: str, proof: str = "", expected: str | None = None) -> dict:
    t = find(brain, name)
    proof = " ".join(proof.split())
    if t["doneWhen"] and not proof:
        raise TaskError(f"'{t['title']}' is done when: {t['doneWhen']}. Close it with the proof: "
                        f"brain task done \"{Path(t['path']).stem}\" --proof \"<what shows it>\"")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    def change(text: str) -> str:
        text = setFields(text, {"status": "done", "done": t["status"] == "done" and t["done"] or today()})
        if proof:
            line = f"- {stamp}: {proof}\n"
            text = addProof(text, line)
        return text
    return update(brain, t["path"], change, expected)


def projects(brain: Path) -> list[str]:
    """Project folder names (projects/<p>/), sorted: where a task can live."""
    root = brain / "projects"
    return sorted(d.name for d in root.iterdir() if d.is_dir() and not d.name.startswith(".")) if root.is_dir() else []


def projectName(brain: Path, name: str) -> str:
    """The project's folder as it is spelled (`Shop` and `shop` are one project); TaskError when there is none."""
    found = projects(brain)
    if not name or name in found:
        return name
    same = [p for p in found if p.casefold() == name.strip().casefold()]
    if not same:
        raise TaskError(f"no project folder projects/{name}/")
    return same[0]


def ofProject(t: dict, project: str) -> bool:
    return t["project"].casefold() == project.strip().casefold()


def edit(brain: Path, rel: str, expected: str, title: str | None = None, due: str | None = None,
         doneWhen: str | None = None, status: str | None = None, project: str | None = None, proof: str = "",
         notes: str | None = None) -> dict:
    """Change a task note's title, due, doneWhen, status and project in one write (version checked against
    expected). A new project moves the file to projects/<p>/ ("" : tasks/); the file name stays. Done follows the
    completion contract (proof when doneWhen)."""
    path = brain / rel
    t = load(brain, path) if path.is_file() else None
    if t is None:
        raise TaskError(f"no task note {rel}")
    if status is not None and status not in STATUSES:
        raise TaskError(f"status must be one of {', '.join(STATUSES)}")
    checkDue(due)
    title = " ".join(title.split()) if title is not None else None
    if title == "":
        raise TaskError("give the task's title")
    proof = " ".join(proof.split())
    closing = status == "done" and t["status"] != "done"
    if closing and (doneWhen if doneWhen is not None else t["doneWhen"]) and not proof:
        raise TaskError(f"'{t['title']}' is done when: {t['doneWhen'] or doneWhen}; give the proof")
    moved = project is not None and not ofProject(t, project)
    project = projectName(brain, project) if moved else project

    def change(text: str) -> str:
        values = {k: v for k, v in (("due", due), ("doneWhen", doneWhen), ("status", status)) if v is not None}
        if moved:
            values["project"] = project
            text = re.sub(r"(?m)^Project: \[\[[^\]\n]*\]\][ \t]*\r?\n?", "", text)
            if project:
                at = frontEnd(text)
                text = text[:at] + TITLE.sub(lambda m: f"{m.group()}\n\nProject: [[{project}]]", text[at:], count=1)
        if closing:
            values["done"] = today()
        elif status and status != "done":
            values |= reopened(t)
        text = setFields(text, values)
        if notes is not None and notes.strip("\n").rstrip() != t["description"]:
            text = setDescription(text, notes)
        if title is not None and title != t["title"]:
            at = frontEnd(text)
            body, n = TITLE.subn(lambda _: f"# {title}", text[at:], count=1)
            text = text[:at] + (body if n else f"# {title}\n" + body)
        if closing and proof:
            line = f"- {datetime.now():%Y-%m-%d %H:%M}: {proof}\n"
            text = addProof(text, line)
        return text

    if not moved:
        return update(brain, rel, change, expected)
    now = update(brain, rel, change, expected)  # the text first, then the place: a failure between leaves one whole note
    folder = brain / "projects" / project if project else brain / "tasks"
    if folder == path.parent:  # only its field named another project
        return now
    with lock.held(brain, LOCK):
        target, n = folder / path.name, 2
        while target.exists():
            target, n = folder / f"{path.stem}-{n}.md", n + 1
        fsUtil.check(target, brain)
        target.parent.mkdir(parents=True, exist_ok=True)
        journaled(brain, target)
        try:
            fsUtil.replace(path, target, expect=None)  # a rename: nothing is deleted
        except (FileNotFoundError, fsUtil.Changed):
            raise Changed(f"{rel} was moved or deleted; read it again") from None
    return load(brain, target)


def isDay(text: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", text or "") and date.fromisoformat(text))
    except ValueError:  # 2026-13-45, typed by hand
        return False


def due(t: dict) -> str:
    """'late', 'today' or ''."""
    if t["status"] not in OPEN or not isDay(t["due"]):
        return ""
    return "late" if t["due"] < today() else "today" if t["due"] == today() else ""


def contextLine(brain: Path, project: str | None = None, limit: int = 4) -> str:
    """One session start line: open task count, the late ones and those due today or within SOON days (names cut), the nearest day
    first. '' when nothing is due."""
    found = [t for t in all(brain) if t["status"] in OPEN and (not project or ofProject(t, project))]
    until = f"{date.today() + timedelta(days=SOON):%Y-%m-%d}"
    near = lambda t: abs((date.fromisoformat(t["due"]) - date.today()).days)  # noqa: E731
    hot = sorted((t for t in found if due(t) or isDay(t["due"]) and t["due"] <= until), key=near)
    if not hot:
        return ""
    shown = ", ".join(f"{label(t)} ({ {'late': 'late ' + t['due'], 'today': 'today'}.get(due(t), t['due'])})"
                      for t in hot[:limit]) + (f" +{len(hot) - limit}" if len(hot) > limit else "")
    return f"Tasks: {len(found)} open; due: {shown}. List: brain task list."


def label(t: dict) -> str:
    """A task's short name for the start line: its title when the file name only says when it was made, else the file name."""
    name = Path(t["path"]).name
    return t["title"][:LABEL] if names.MADE_NAME.match(name) else Path(name).stem
