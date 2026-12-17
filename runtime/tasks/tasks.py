"""Task notes: one note per bigger task (frontmatter `type: task`), for `brain task`, the web board and session start.

A task note (templates/task.md): frontmatter type, status, owner, due, doneWhen, reviewAt, project; `# title`;
`## Notes`; when done `## Done` with dated proof lines. Small todos stay checkboxes in plans/ and project notes.
Where: projects/<p>/<taskName>.md with --project (the project folder must exist), else tasks/<taskName>.md.
Found in tasks/, projects/ and areas/ (not private/); only a file whose first HEAD bytes say `type: task` is read
whole, so session start stays fast.

Statuses: inbox, active, waiting, blocked, done, cancelled (doctor warns on others).
Completion contract: a task with `doneWhen` is closed only with a proof line (what shows doneWhen is met: a commit,
a file, a link, a test result); without doneWhen a proof is optional. Writes take the "tasks" lock, write atomically,
and check the version: a caller that read the note gives its hash, and a note changed since is not overwritten.
"""

import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path

from core import fsUtil, lock

STATUSES = ("inbox", "active", "waiting", "blocked", "done", "cancelled")
OPEN = ("inbox", "active", "waiting", "blocked")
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


def title(text: str, rel: str) -> str:
    m = re.search(r"^#\s+(.+)$", text, re.M)
    return m.group(1).strip() if m else Path(rel).stem


def camel(text: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", text.translate(str.maketrans("çğıİöşüÇĞÖŞÜ", "cgiIosuCGOSU")))
    if not words:
        return "task"
    name = words[0].lower() + "".join(w[:1].upper() + w[1:] for w in words[1:])
    return name[:40]


def walk(brain: Path):
    for top in WHERE:
        if (brain / top).is_dir():
            for path in fsUtil.walkFiles(brain / top, SKIP):
                if path.suffix.lower() == ".md":
                    yield path


def load(brain: Path, path: Path) -> dict | None:
    try:
        with open(path, "rb") as f:
            if not IS_TASK.search(f.read(HEAD)):
                return None
        text = fsUtil.readText(path)
    except (OSError, UnicodeDecodeError):
        return None
    f = fields(text)
    if f.get("type") != "task":
        return None
    rel = path.relative_to(brain).as_posix()
    project = f.get("project") or (rel.split("/")[1] if rel.startswith("projects/") and rel.count("/") >= 2 else "")
    return {"path": rel, "title": title(text, rel), "status": f.get("status") or "inbox", "due": f.get("due", ""),
            "owner": f.get("owner", ""), "doneWhen": f.get("doneWhen", ""), "project": project,
            "done": f.get("done", ""), "hash": digest(text)}


def all(brain: Path) -> list[dict]:  # noqa: A001 (module function, called as tasks.all)
    out = [t for t in (load(brain, p) for p in walk(brain)) if t]
    rank = {s: i for i, s in enumerate(STATUSES)}
    return sorted(out, key=lambda t: (rank.get(t["status"], 9), t["due"] or "9999", t["title"].lower()))


def find(brain: Path, name: str) -> dict:
    """A task by path, file name or title (case ignored)."""
    found = all(brain)
    key = name.replace("\\", "/").strip().lower().removesuffix(".md")
    exact = [t for t in found if t["path"].lower().removesuffix(".md") == key
             or Path(t["path"]).stem.lower() == key or t["title"].lower() == key]
    if len(exact) == 1:
        return exact[0]
    part = [t for t in found if key in t["title"].lower() or key in Path(t["path"]).stem.lower()]
    if len(exact) > 1 or len(part) > 1:
        raise TaskError(f"several tasks match '{name}': " + ", ".join(t["path"] for t in (exact or part)[:5]))
    if not part:
        raise TaskError(f"no task matches '{name}' (brain task list)")
    return part[0]


def journaled(brain: Path, path: Path) -> None:
    """An agent ran this command (its session id in the environment): keep the file for `brain undo`."""
    try:
        from undo import journal  # noqa: PLC0415
        journal.fromEnvironment(brain, [path.relative_to(brain).as_posix()])
    except Exception:
        pass


def today() -> str:
    return f"{date.today():%Y-%m-%d}"


def add(brain: Path, text: str, project: str = "", due: str = "", doneWhen: str = "", status: str = "inbox",
        owner: str = "") -> str:
    """New task note; returns its rel."""
    text = " ".join(text.split())
    if not text:
        raise TaskError("give the task's title")
    if status not in STATUSES:
        raise TaskError(f"status must be one of {', '.join(STATUSES)}")
    if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        raise TaskError("due must be YYYY-MM-DD")
    if project:
        folder = brain / "projects" / project
        if not folder.is_dir():
            raise TaskError(f"no project folder projects/{project}/")
    else:
        folder = brain / "tasks"
    stem, n = camel(text), 2
    path = folder / f"{stem}.md"
    while path.exists():
        path, n = folder / f"{stem}{n}.md", n + 1
    template = brain / "templates" / "task.md"
    body = fsUtil.readText(template) if template.is_file() else "---\ntype: task\n---\n# taskName\n\n## Notes\n"
    heading = f"# {text}" + (f"\n\nProject: [[{project}]]" if project else "")
    body = re.sub(r"(?m)^#[ \t]+taskName[ \t]*$", lambda _: heading, body, count=1)
    body = setFields(body, {"type": "task", "status": status, "owner": owner, "due": due, "doneWhen": doneWhen,
                            **({"project": project} if project else {}), "created": today()})
    with lock.held(brain, LOCK):
        folder.mkdir(parents=True, exist_ok=True)
        journaled(brain, path)
        fsUtil.atomicWrite(path, body, root=brain)
    return path.relative_to(brain).as_posix()


def update(brain: Path, rel: str, change, expected: str | None = None) -> dict:
    path = brain / rel
    with lock.held(brain, LOCK):
        text = fsUtil.readText(path)
        if expected and digest(text) != expected:
            raise Changed(f"{rel} changed since it was read; read it again")
        new = change(text)
        if new != text:
            journaled(brain, path)
            fsUtil.atomicWrite(path, new, root=brain)
    return load(brain, path)


def move(brain: Path, name: str, status: str, expected: str | None = None, proof: str = "") -> dict:
    if status not in STATUSES:
        raise TaskError(f"status must be one of {', '.join(STATUSES)}")
    t = find(brain, name)
    if status == "done":
        return done(brain, name, proof, expected)
    return update(brain, t["path"], lambda text: setFields(text, {"status": status}), expected)


def done(brain: Path, name: str, proof: str = "", expected: str | None = None) -> dict:
    t = find(brain, name)
    proof = " ".join(proof.split())
    if t["doneWhen"] and not proof:
        raise TaskError(f"'{t['title']}' is done when: {t['doneWhen']}. Close it with the proof: "
                        f"brain task done \"{Path(t['path']).stem}\" --proof \"<what shows it>\"")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")

    def change(text: str) -> str:
        text = setFields(text, {"status": "done", "done": today()})
        if proof:
            line = f"- {stamp}: {proof}\n"
            m = re.search(r"(?m)^## Done[ \t]*$", text)
            text = (text[:m.end()] + "\n" + line + text[m.end() + 1:] if m else text.rstrip("\n") + "\n\n## Done\n" + line)
        return text
    return update(brain, t["path"], change, expected)


def due(t: dict) -> str:
    """'late', 'today' or ''."""
    if t["status"] not in OPEN or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", t["due"] or ""):
        return ""
    return "late" if t["due"] < today() else "today" if t["due"] == today() else ""


def contextLine(brain: Path, project: str | None = None, limit: int = 4) -> str:
    """One session start line: open task count, due today, late (names cut). '' when nothing is due."""
    found = [t for t in all(brain) if t["status"] in OPEN and (not project or t["project"] == project)]
    hot = [t for t in found if due(t)]
    if not hot:
        return ""
    names = ", ".join(f"{Path(t['path']).stem} ({'late ' + t['due'] if due(t) == 'late' else 'today'})"
                      for t in hot[:limit]) + (f" +{len(hot) - limit}" if len(hot) > limit else "")
    return f"Tasks: {len(found)} open; due: {names}. List: brain task list."
