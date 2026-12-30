"""brain doctor: check a brain's health; with fix=True repair what is safe.

Output (run): the first line is "All fine" or "N items need you" (N = error, warn and fixable items in the list),
then the most important SHOW items and "+N more", then the reminders (level remind: due reviews, waiting inbox,
raw captures to trash; shown, never counted); --all lists everything (info too), --json prints all items.
Each check runs in its own try/except: a crashing check is one "check <name> failed" item, the others still run.
A note that cannot be read is reported as unreadable, never treated as empty. private/ files (any folder named
private, at any depth) are only counted, never named. A fix is offered (fixable) only if it would change something.

Safe repairs: create missing folders, memory files and knowledge/index.md, move due session cards to diary/ (brain cards), put brain's own entries
into the agents' hook files of the brain, drop links.json entries whose project folder is gone (not when its drive or share is missing),
rewrite the commands of brain's own hook handlers in linked folders that are not in today's form (never adds back what the
user removed), add once a hook event that brain link began writing after the folder was linked (links.json hookSet),
remove brain's own temp files left by interrupted writes. Everything else is reported.
"""

import contextlib
import difflib
import hashlib
import json
import os
import posixpath
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import unquote

from clients import agents, hookFile, link as linkTool
from clients.link import readJson
from context import build as context
from core import fsUtil, hookSafe, names, paths, pythonCheck, settings
from core.sections import withoutCode
from install import manifest, update, userBlock
from memory import cards
from safety import secretScan
from safety.textClean import neutralize
from search import index
from tasks import repeats
from trash import trash

FOLDERS = ["inbox", "plans", "diary", "projects", "areas", "knowledge", "resources", "attachments", "archive", "templates",
           "memory", "skillsLocal", "lastSessions", "tasks", "notes"]
MEMORY = {"profile": "Profile", "soul": "Soul", "rules": "Rules", "threads": "Open Threads", "journal": "Journal"}
SYSTEM = ["AGENTS.md", "CLAUDE.md", ".claude/settings.json", ".brain/hooks/sessionStart.py", ".brain/hooks/stop.py", ".brain/hooks/sessionEnd.py",
          ".brain/hooks/preToolUse.py", ".brain/hooks/userPrompt.py", ".brain/brain.py"]
SKIP_DIRS = {".brain", ".git", ".claude", ".codex", ".agents", ".obsidian", "trash", "__pycache__"}
NEED = ("error", "warn", "fixable")  # levels that need the user; "N items need you" counts these
ORDER = ["error", "warn", "fixable", "fixed", "remind", "info"]  # remind: shown without --all, not counted
SHOW = 5  # items shown without --all
# thresholds
MAX_THREADS = 4         # open threads in memory/threads.md
MAX_RULES = 35          # rules in memory/rules.md (struck-through ones not counted)
THREAD_STALE_DAYS = 14  # a thread whose Status date is older is stale
THREADS_CHARS = 8000    # memory/threads.md size limit (decision 9.4)
INBOX_OLD_DAYS = 14
STALE_DAYS = 30         # active project note untouched
KNOWLEDGE_STALE_DAYS = 180
LONG_NOTE_CHARS = 20000
SOUL_CHARS = 600        # docs/design.md, brain format section: soul is never cut, so keep it small
PROFILE_CHARS = 2500    # profile is never cut either
HOOK_ERROR_DAYS = 7     # report hook crashes this recent
LIST = 5                # names listed in one aggregated item
NAME_MAX = 160          # characters of each
DUP_MIN_CHARS = 80      # a paragraph this long, the same in two notes, is copied text
DUP_PARAGRAPHS = 3
WIKILINK = re.compile(r"!?\[\[([^\]]+)\]\]")
MDLINK = re.compile(r"\[[^\]]*\]\((<[^>\n]+>|[^)\s]+)(?:\s+[\"'(][^)\n]*)?\)")  # [t](path), [t](<a b.md>), [t](p "title")
BAD_NAME = re.compile(r"[^A-Za-z0-9._-]")
TASK_STATUS = {"inbox", "active", "waiting", "blocked", "done", "cancelled"}
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
DAY_FOLDERS = ("plans", "diary")
CONFLICT_NAME = re.compile(r"conflicted copy|\(conflict|\.sync-conflict-|\[conflict\]|\.conflict-[A-Za-z0-9]+-\d{4}-", re.I)
COPY_NAME = re.compile(r"^(.+?) \(\d+\)$")  # Drive/OneDrive/Windows: "name (1).md"
NUM_COPY = re.compile(r"^(.+?) \d+$")         # iCloud/macOS: "name 2.md"; also a normal title ("python 3"), so the
COPY_SIMILAR = 0.8                            # content must match too (line similarity at least this)
GIT_MARK = re.compile(r"^(<{7}|>{7})(?: |$)", re.M)
CLAUDE_FILES = [Path(".claude") / "settings.json", linkTool.SETTINGS]


def frontmatter(text: str) -> dict:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    pairs = (l.split(":", 1) for l in text[3:end].splitlines() if ":" in l) if end != -1 else []
    return {k.strip().lower(): re.sub(r"^([\"'])(.*)\1$", r"\2", v.strip()) for k, v in pairs}


def readBytes(path: Path) -> bytes:
    return path.read_bytes()


def mtime(path: Path) -> float | None:
    """File time, or None if the file went away (sync running) or cannot be read."""
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def ago(today: date, days: int) -> str:
    return f"{today - timedelta(days=days):%Y-%m-%d}"


def short(names: list[str]) -> str:
    return ", ".join(n if len(n) <= NAME_MAX else n[:NAME_MAX - 3] + "..." for n in names[:LIST]) + (f" (+{len(names) - LIST})" if len(names) > LIST else "")


class Note:
    def __init__(self, path: Path, rel: str):
        self.path, self.rel = path, rel
        self.parts = rel.split("/")
        self.private = fsUtil.isPrivate(rel)
        self.text: str | None = None  # .md only; None: not read (other file, private) or unreadable
        self.error = ""               # unreadable: error class
        self.mark: list[int] = []     # its time and size just before text was read


class Doctor:
    def __init__(self, brain: Path, fix: bool, today: date):
        self.brain, self.fix, self.today = brain, fix, today
        self.items: list[dict] = []
        self.current = ""
        self._notes: list[Note] | None = None

    def add(self, level: str, message: str) -> None:
        self.items.append({"check": self.current, "level": level, "message": neutralize(" ".join(message.split()))})  # it may quote a note

    def repair(self, message: str, action) -> None:
        if self.fix:
            try:
                action()
            except OSError as e:  # one that cannot be repaired never stops the others
                self.add("warn", f"{message}: could not be repaired ({e.strerror or type(e).__name__}); read-only, or open in another program?")
                return
            self.add("fixed", message)
        else:
            self.add("fixable", message)

    def notes(self) -> list[Note]:
        """Files outside tool, runtime and trash folders; .md read once (private/ never)."""
        if self._notes is None:
            self._notes = []
            for f in sorted(fsUtil.walkFiles(self.brain, SKIP_DIRS)):  # not .git/, trash/, links or junctions
                n = Note(f, f.relative_to(self.brain).as_posix())
                if f.suffix.lower() == ".md" and not n.private:
                    try:
                        st = f.stat()
                        n.mark = [st.st_mtime_ns, st.st_size]
                        n.text = readBytes(f).decode("utf-8-sig", errors="replace").replace("\r\n", "\n")
                    except OSError as e:
                        n.error = type(e).__name__
                self._notes.append(n)
        return self._notes

    def note(self, rel: str) -> Note | None:
        return next((n for n in self.notes() if n.rel == rel), None)

    def readable(self) -> list[Note]:
        """Readable .md notes outside private/."""
        return [n for n in self.notes() if n.text is not None]


# ---- checks: each adds items to d; run() isolates them ----

def checkStructure(d: Doctor) -> None:
    brain = d.brain
    for name in FOLDERS:
        if not (brain / name).is_dir():
            d.repair(f"missing folder {name}/", lambda n=name: (brain / n).mkdir(parents=True))
    for stem, title in MEMORY.items():
        file = brain / "memory" / f"{stem}.md"
        if not file.is_file():
            d.repair(f"missing memory/{stem}.md", lambda f=file, t=title: (
                fsUtil.atomicWrite(f, f"# {t}\n", root=brain)))
    if (brain / "knowledge").is_dir() and not (brain / "knowledge" / "index.md").is_file():
        d.repair("missing knowledge/index.md", lambda: fsUtil.atomicWrite(
            brain / "knowledge" / "index.md", "# Knowledge\n", root=brain))
    if (brain / "projects").is_dir():
        for p in sorted(x for x in (brain / "projects").iterdir() if x.is_dir() and x.name != "private"):
            if not (p / f"{p.name}.md").is_file():
                d.add("warn", f"project note missing: projects/{p.name}/{p.name}.md")


def checkUnreadable(d: Doctor) -> None:
    for n in d.notes():
        if n.error:
            d.add("warn", f"{n.rel}: could not read ({n.error}); not checked (this is not the same as empty)")
        elif n.text and (n.text.count("\ufffd") or "\0" in n.text):
            try:
                readBytes(n.path).decode("utf-8")
                if "\0" in n.text:
                    d.add("warn", f"{n.rel}: holds zero bytes instead of text (the computer went off while a program wrote it?); look "
                                  "for an older copy in trash/, the backups (brain rollback --list) or the GitHub history")
            except UnicodeDecodeError:  # another program's code page: git, search and the web page read it wrong
                d.repair(f"{n.rel} is not UTF-8 (the old file goes to trash/)", lambda n=n: toUtf8(d.brain, n))
            except OSError:
                pass


def toUtf8(brain: Path, n: Note) -> None:
    raw = readBytes(n.path)
    dst = trash.freePlace(brain, n.rel)
    fsUtil.atomicWrite(dst, raw, root=brain)
    try:
        fsUtil.atomicWrite(n.path, fsUtil.decode(raw), root=brain, expect=raw)
    except OSError:
        fsUtil.unlink(dst)  # the note is as it was: no copy for every try
        trash.removeEmpty(brain / trash.TRASH)
        raise


def checkSettings(d: Doctor) -> None:
    """The user's own file: named, never repaired."""
    try:
        if not isinstance(json.loads(fsUtil.readText(d.brain / settings.FILE) or "{}"), dict):
            raise ValueError
    except OSError:  # there is none, or a program holds it
        pass
    except (ValueError, RecursionError):
        d.add("warn", f"{settings.FILE} cannot be read as JSON, so the brain's title is not known: correct it, or move it to the trash")


def checkSystem(d: Doctor) -> None:
    brain = d.brain
    for rel in SYSTEM:
        if not (brain / rel).is_file():
            d.add("error", f"missing {rel}: run brain update --force (or deploy from brainDev)")
    damaged = agents.unreadable(brain)
    for rel in agents.outdated(brain):
        what = "cannot be read (the old file goes to trash/)" if rel in damaged else "is missing or lacks brain's hooks of today (brain moved?)"
        d.repair(f"{rel} {what}", lambda r=rel: agents.writeBrainFiles(brain, [r]))
    agentsFile = brain / userBlock.FILE
    if agentsFile.is_file() and userBlock.broken(readBytes(agentsFile)):
        d.add("warn", "AGENTS.md: user rules markers are broken (one missing, doubled or in the wrong order); "
                      "the next deploy copies the file to trash/ and writes an empty block. Fix the markers first")
    if update.unfinished(brain):
        d.add("error", "the last update or rollback was cut short, brain's program files are half old, half new: run brain update --force")
    version = update.installed(brain).get("version")
    d.add("info", f"version {version}") if version else d.add("warn", "no version in .brain/version.txt")


def checkManifest(d: Doctor) -> None:
    """Managed files changed in the brain since the last deploy (deploy backs them up to trash/ and warns)."""
    known = manifest.read(d.brain).get("files")
    if not isinstance(known, dict):
        d.add("warn", f"{paths.RUNTIME_DIR}/{manifest.FILE} is missing or cannot be read, so changed system files are not noticed: "
                      "brain update --force writes it again")
        return
    changed, missing = [], []
    for rel, digest in sorted(known.items()):
        file = d.brain / rel
        if not isinstance(digest, str):
            continue
        if not file.is_file():
            missing += [] if rel in SYSTEM else [rel]
        elif manifest.digest(rel, readBytes(file)) != digest:
            changed.append(rel)
    if changed:
        d.add("warn", f"{len(changed)} brain-owned files changed in the brain: {short(changed)}. The next deploy copies "
                      "them to trash/ and replaces them; keep own rules in the AGENTS.md user block, skill additions "
                      "in skillsLocal/")
    if missing:
        d.add("warn", f"{len(missing)} brain-owned files missing: {short(missing)} (brain update --force)")


def hookCommands(path: Path, agy: bool = False) -> list[tuple[str, str]]:
    """(event, command) pairs of a hook file; raises ValueError for invalid JSON."""
    data = readJson(path)
    events = data.get(agents.AGY_KEY, {}) if agy else data.get("hooks", {})
    out = []
    for event, groups in events.items() if isinstance(events, dict) else []:
        for group in groups if isinstance(groups, list) else []:
            handlers = [group] if agy else (group.get("hooks", []) if isinstance(group, dict) else [])
            for h in handlers:
                if isinstance(h, dict) and isinstance(h.get("command"), str):
                    out.append((event, h["command"]))
    return out


def hookProblems(folder: Path, brain: Path) -> dict:
    """Brain hook commands (scripts in some .brain/ folder) of a folder: problems by kind.
    unreadable: [file]; gone: [script] (other brains' paths; this brain's old paths: link.staleFound);
    python: [(exe, what is wrong)]; other: [brain] (another brain's hooks too); twice: [(event, script)]."""
    out = {"unreadable": [], "gone": [], "python": [], "other": [], "twice": []}
    files = {"claude": CLAUDE_FILES, "codex": [linkTool.CODEX_HOOKS], "antigravity": [linkTool.AGY_HOOKS]}
    ownRuntime = f"{(brain / '.brain').as_posix()}/".lower()
    for agent, rels in files.items():
        seen: dict[tuple[str, str], tuple[int, str]] = {}
        for rel in rels:
            if not (folder / rel).is_file():
                continue
            try:
                commands = hookCommands(folder / rel, agent == "antigravity")
            except (OSError, ValueError) as e:
                out["unreadable"].append((rel.as_posix(), type(e).__name__))
                continue
            for event, cmd in commands:
                if not (script := hookFile.script(cmd, folder)):
                    continue
                key = (event, os.path.normcase(script))
                seen[key] = (seen.get(key, (0, ""))[0] + 1, Path(script).name)
                if not script.lower().startswith(ownRuntime):
                    if not Path(script).is_file():
                        out["gone"].append(script)
                    elif hookFile.isHook(cmd, folder):
                        out["other"].append(script[:script.lower().rfind("/.brain/")])
                exe = cmd[1:].split('"', 1)[0] if cmd.startswith('"') else cmd.split(" ", 1)[0]
                if wrong := pythonCheck.problem(exe):
                    out["python"].append((exe, wrong))
        out["twice"] += [(e, name) for (e, _), (n, name) in seen.items() if n > 1]
    return {k: list(dict.fromkeys(v)) for k, v in out.items()}


def reportHooks(d: Doctor, problems: dict, where: str) -> None:
    for rel, error in problems["unreadable"]:
        d.add("warn", f"{where}: hook file {rel} could not be read ({error}); its hooks do not run")
    for s in problems["gone"]:
        d.add("warn", f"{where}: a hook runs a brain script that does not exist: {s} (brain moved? "
              + ("run brain setup in this brain)" if where == "brain" else "run brain link again)"))
    for other in problems["other"]:
        d.add("warn", f"{where}: the hooks of another brain run too ({other}); "
              + ("run brain setup in this brain" if where == "brain" else "run brain link again") + " to keep only this one")
    for exe, wrong in problems["python"]:
        d.add("warn", f"{where}: hook command starts {exe}, {wrong}; brain hooks do not run")
    for event, script in problems["twice"]:
        d.add("warn", f"{where}: hook {event} {script} is registered twice (it runs twice); remove one")


def checkHooks(d: Doctor) -> None:
    problems = hookProblems(d.brain, d.brain)
    reportHooks(d, problems, "brain")
    since = ago(d.today, HOOK_ERROR_DAYS)
    if recent := [e for e in hookSafe.errors(d.brain) if str(e.get("time", "")) >= since]:
        last = recent[-1]
        d.add("warn", f"{len(recent)} hook errors in the last {HOOK_ERROR_DAYS} days, last {last.get('time')} "
                      f"{last.get('hook')}: {last.get('error')} (list: {hookSafe.HOOK_ERRORS})")


def checkTemps(d: Doctor) -> None:
    if temps := fsUtil.staleTemps(d.brain):  # count only: a path could name a private/ folder
        d.repair(f"{len(temps)} temp files left by interrupted writes", lambda: [fsUtil.removeTemp(t) for t in temps])
    if (d.brain / paths.ROLLING).is_dir():
        from install import rollback  # noqa: PLC0415  (it imports deploy, which imports this module)
        d.repair("a copy left by a rollback that was cut short", lambda: rollback.dropCopy(d.brain))


def dropLink(path: str) -> None:
    linkTool.saveLinks(lambda links: links.pop(path, None))


def checkLinks(d: Doctor) -> None:
    """Linked folders of this brain (links.json is disposable, K6: broken or wrong-shaped counts as empty)."""
    brain = d.brain
    try:
        raw = readJson(linkTool.LINKS_FILE)
    except (OSError, ValueError, RecursionError, UnicodeDecodeError):
        raw = None
    if raw is None or not isinstance(raw, dict):
        d.add("info", f"{linkTool.LINKS_FILE.name} could not be read or has the wrong shape; counted as empty "
                      "(brain link in each project folder writes it again)")
    ours = linkTool.linksOf(brain)
    for p, info in linkTool.loadLinks().items():
        if p not in ours and linkTool.isGone(info) and Path(p).is_dir():
            d.add("warn", f"linked folder {p} still names a brain that is not there any more ({info['brain']}): there, "
                          "`brain link` ties it to this brain, `brain unlink` takes it out")
    for p, info in ours.items():
        project = Path(p)
        if not project.is_dir():
            if Path(project.anchor or ".").exists():
                d.repair(f"linked folder is gone: {p}", lambda p=p: dropLink(p))
            else:  # drive unplugged or share offline: keep it, it may come back
                d.add("info", f"linked folder not reachable now (drive or share not connected?): {p}")
            continue
        if not any((project / rel).is_file() for rel in (linkTool.SETTINGS, linkTool.CODEX_HOOKS, linkTool.AGY_HOOKS)):
            d.add("warn", f"linked folder has no brain settings: {p} (run brain link there again)")
        if away := linkTool.putAway(brain, linkTool.linkName(p, info)):
            d.add("remind", f"linked folder {p}: its project was put away ({away}/). Done with it: brain unlink \"{p}\"; "
                            f"going on: move that folder back to projects/")
        problems = hookProblems(project, brain)
        reportHooks(d, problems, f"linked folder {p}")
        newHooks(d, p, info)
        name, stale = linkTool.linkName(p, info), linkTool.staleHooks(project, brain)
        what = f"runs old brain hook paths ({', '.join(stale)})" if stale else "runs brain's hooks with an older form of the command"
        if linkTool.rewriteHooks(project, brain, name, list(linkTool.FILES), dry=not d.fix):  # only what would really change
            d.add("fixed" if d.fix else "fixable", f"linked folder {what}: {p}")
        elif stale or linkTool.oldForm(project, brain, name):
            d.add("warn", f"linked folder {what}: {p}; --fix cannot rewrite it (file tracked by git, not valid JSON, "
                          ".claude/settings.json or an event brain link does not write), change it by hand or run brain link there again")


def markHookSet(path: str) -> None:
    """links.json: this link now has every hook event of link.HOOK_SET."""
    linkTool.saveLinks(lambda links: links[path].update(hookSet=linkTool.HOOK_SET) if path in links else None)


def newHooks(d: Doctor, p: str, info: dict) -> None:
    """A link made before link wrote some hook event (links.json hookSet): --fix adds it once (link.addNewHooks)."""
    agentList = info.get("agents") if isinstance(info.get("agents"), list) else ["claude"]
    pending = {a: e for a in agentList if isinstance(a, str) and (e := linkTool.newEvents(info, a))}
    if not pending:
        return
    name = linkTool.linkName(p, info)
    done, blocked = linkTool.addNewHooks(Path(p), d.brain, name, pending, dry=not d.fix)
    events = ", ".join(dict.fromkeys(e for a in done for e in pending[a]))
    if done:
        d.add("fixed" if d.fix else "fixable", f"linked folder lacks new brain hooks ({events}): {p}")
    if blocked:
        d.add("warn", f"linked folder lacks new brain hooks for {', '.join(blocked)} and --fix cannot add them (file "
                      f"tracked by git or not valid JSON): {p}; run brain link there again")
    elif d.fix:
        markHookSet(p)  # done, or nothing to add (the user removed our hooks): never added again


def checkContext(d: Doctor) -> None:
    """Session context: what build() had to cut (cards: older cards, normal) and characters per file."""
    now = datetime.combine(d.today, datetime.now().time())
    sizes: dict = {}
    text = context.build(d.brain, now, report=sizes)
    for rel in context.truncated(text):
        level = "info" if rel == f"{cards.DIR}/" else "warn"
        d.add(level, f"{rel}: not all of it fits the session context (cut at item boundaries). Shorten it.")
    per = ", ".join(f"{rel} {n}" for rel, n in sorted(sizes.items(), key=lambda x: -x[1]) if n > 1)
    d.add("info", f"session context: {len(text)} of {context.TOTAL_BUDGET} chars; {per}")


def checkCards(d: Doctor) -> None:
    now = datetime.combine(d.today, datetime.now().time())
    due = cards.plan(d.brain, now)
    if due and due["moves"]:
        d.repair(f"{cards.DIR}/: {len(due['moves'])} cards due for diary/ (older day or over {cards.CAP} chars;"
                 " see brain cards --preview)", lambda: cards.archive(d.brain, now))


def threadList(text: str, today: date | None = None) -> list[tuple[str, str]]:
    """Open threads of memory/threads.md: (topic, newest Status date or ""). Ends at `## Closed`.
    Open threads are `### topic` headings; old-style `- topic: state` lines before the first heading count too."""
    out, inThreads = [], False
    for line in text.splitlines():
        s = line.strip()
        if re.match(r"^##\s+Closed\b", s, re.I):
            break
        if s.startswith("### "):
            out.append([s[4:].strip(), ""])
            inThreads = True
        elif not inThreads and re.match(r"^[-*]\s+\S", s):
            out.append([s[2:].split(":", 1)[0].strip(), ""])
        elif inThreads and re.match(r"^(?:[-*]\s+)?\**Status\**:", s, re.I) and DAY.search(s):
            out[-1][1] = context.statusDate(s, f"{today or date.today():%Y-%m-%d}")
    return [tuple(t) for t in out]


def checkThresholds(d: Doctor) -> None:
    if (n := d.note("memory/threads.md")) and n.text is not None:
        threads = threadList(n.text, d.today)
        if len(threads) > MAX_THREADS:
            d.add("warn", f"memory/threads.md: {len(threads)} open threads (more than {MAX_THREADS}); "
                          "close, merge or park some under ## Closed")
        if len(n.text) > THREADS_CHARS:
            d.add("warn", f"memory/threads.md: {len(n.text)} chars (more than {THREADS_CHARS}); "
                          "move closed threads to diary/ or archive/")
        limit = ago(d.today, THREAD_STALE_DAYS)
        if old := [f"{t} ({day})" for t, day in threads if day and day < limit]:
            d.add("warn", f"memory/threads.md: {len(old)} threads with a Status older than {THREAD_STALE_DAYS} days: "
                          f"{short(old)}; update or close them")
        for item in context.threadItems(n.text)[0]:
            topic, *lines = item.split("\n")
            if (size := max(map(len, lines), default=0)) > context.THREAD_LINE_MAX:
                d.add("warn", f"memory/threads.md: thread {topic.lstrip('# ')} is too long (a line of {size} chars, "
                              f"sessions see the first {context.THREAD_LINE_MAX}); keep how it stands now, move the "
                              "history to the project note or diary/")
    if (n := d.note("memory/rules.md")) and n.text is not None:
        rules = [l for l in n.text.splitlines() if re.match(r"^[-*]\s+(?!~~)(?![-*\s]*$)\S", l)]  # top level only
        if len(rules) > MAX_RULES:
            d.add("warn", f"memory/rules.md: {len(rules)} rules (more than {MAX_RULES}); merge or drop old ones")
    for rel, limit in (("memory/soul.md", SOUL_CHARS), ("memory/profile.md", PROFILE_CHARS)):
        if (n := d.note(rel)) and n.text is not None and len(n.text.strip()) > limit:
            d.add("warn", f"{rel}: {len(n.text.strip())} chars (keep it under ~{limit}; it is never cut, shorten it yourself)")


def similar(a: Path, b: Path) -> bool:
    """Mostly the same lines (a sync copy of an edited note), not just the same name pattern."""
    try:
        x, y = (f.read_bytes()[:200000].splitlines()[:3000] for f in (a, b))
    except OSError:
        return False
    m = difflib.SequenceMatcher(None, x, y, autojunk=False)
    return m.real_quick_ratio() >= COPY_SIMILAR and m.quick_ratio() >= COPY_SIMILAR and m.ratio() >= COPY_SIMILAR


def checkConflicts(d: Doctor) -> None:
    """Sync conflict copies and git conflict markers: warn only, nothing is moved (9.8). A conflict copy that was kept, its
    note is gone: --fix gives it the note's name (links go there)."""
    known = {n.rel: n for n in d.notes()}
    there = {posixpath.basename(rel) for rel in known}  # also where the note was moved to

    def original(m) -> Note | None:
        return known.get(f"{posixpath.dirname(n.rel)}/{m.group(1)}{n.path.suffix}".lstrip("/")) if m else None
    for n in d.notes():
        if n.private:
            continue
        if (one := names.copyOf(n.rel)) and posixpath.basename(one) not in there and not (d.brain / one).exists():
            d.repair(f"conflict copy without its note: {n.rel} is {one} again", lambda n=n, one=one: n.path.rename(d.brain / one))
            there.add(posixpath.basename(one))
            continue
        twin = original(NUM_COPY.match(n.path.stem))
        if (CONFLICT_NAME.search(n.path.name) or original(COPY_NAME.match(n.path.stem))
                or (twin and similar(n.path, twin.path))):
            d.add("warn", f"sync conflict copy: {n.rel}; compare it with the original, keep one (brain trash the other)")
        if n.text and len(GIT_MARK.findall(withoutCode(n.text))) >= 2:  # markers shown in a code block are examples
            d.add("warn", f"{n.rel}: git conflict markers (<<<<<<< / >>>>>>>); resolve them, agents read both sides")


def checkNames(d: Doctor) -> None:
    for n in d.notes():
        if n.private:
            continue
        if BAD_NAME.search(n.path.name) and n.parts[0] != "attachments":  # tools name pasted files
            d.add("warn", f"name with space or special character: {n.rel}")
        if n.parts[0] in DAY_FOLDERS and len(n.parts) == 2 and n.path.suffix.lower() == ".md" \
                and not names.dayOf(n.path.name, n.parts[0]) and n.rel != repeats.REL and not cards.isMoved(n.rel):
            d.add("warn", f"{n.parts[0]} note not named {names.dayName(n.parts[0], 'YYYY-MM-DD')}: {n.rel}")


def secretsKnown(brain: Path) -> tuple[Path, str]:
    """Where what the secret check found is kept (losable), and the version of the check: scanning every note takes seconds
    in a big brain, so an unchanged one is not looked at again."""
    return (paths.DATA_DIR / "doctor" / index.brainKey(brain) / "secrets.json",
            hashlib.sha256(Path(secretScan.__file__).read_bytes()).hexdigest()[:16])


def checkSecrets(d: Doctor) -> None:
    file, code = secretsKnown(d.brain)
    try:
        known = readJson(file)
        known = known["notes"] if known.get("code") == code and isinstance(known.get("notes"), dict) else {}
    except (OSError, ValueError, RecursionError, AttributeError):
        known = {}
    now, found = {}, []
    for n in d.readable():
        old = known.get(n.rel)
        kinds = old[2] if isinstance(old, list) and len(old) == 3 and old[:2] == n.mark else secretScan.scan(n.text)
        now[n.rel] = [*n.mark, kinds]
        if kinds:
            found.append(f"{n.rel} ({', '.join(kinds)})")
    if found:
        d.add("remind", f"looks like a secret in {len(found)} notes: agents can read it, sync and backups keep it as plain text; not wanted: "
                        f"move it to private/: {short(found)}")
    if now != known:
        with contextlib.suppress(OSError):
            fsUtil.atomicWrite(file, json.dumps({"code": code, "notes": now}))


def checkNoteFields(d: Doctor) -> None:
    """Task status, due reviewAt (one remind item), active projects untouched for long."""
    today = f"{d.today:%Y-%m-%d}"
    reviews = []
    for n in d.readable():
        head = frontmatter(n.text)
        if head.get("type") == "task" and head.get("status") not in TASK_STATUS and n.parts[0] != "templates":
            d.add("warn", f"task status '{head.get('status', '')}' not one of {', '.join(sorted(TASK_STATUS))}: {n.rel}")
        due = head.get("reviewat", "")  # keys are lowercased
        if due and DAY.fullmatch(due[:10]) and due[:10] <= today:
            reviews.append(f"{n.rel} ({due[:10]})")
        if n.parts[0] == "projects" and n.path.stem == n.path.parent.name and head.get("status", "").lower() == "active":
            if (t := mtime(n.path)) is not None and (age := (d.today - date.fromtimestamp(t)).days) > STALE_DAYS:
                d.add("info", f"active project untouched for {age} days: {n.rel} (done? brain unlink "
                              f"{n.path.parent.name} --archive)")
    if reviews:
        d.add("remind", f"review due (reviewAt reached) for {len(reviews)} notes: {short(sorted(reviews))}")


def rawInUse(d: Doctor, raw: Note) -> bool:
    """A raw capture is still in use while a note in its `usedIn:` exists outside archive/ and is not done
    (status done or cancelled), 9.4."""
    front = re.match(r"---\n(.*?)\n---", raw.text or "", re.S)
    used = re.search(r"(?im)^usedIn:.*(?:\n(?:[ \t]+|-[ \t]).*)*", front[1]) if front else None  # on one line, or a line each
    for name in re.findall(r"\[\[([^\[\]|#]+)", used[0] if used else ""):
        stem = name.strip().rsplit("/", 1)[-1].removesuffix(".md")
        for n in d.readable():
            if n.path.stem == stem and n.parts[0] != "archive" and n.parts[:2] != ["inbox", ".raw"] \
                    and frontmatter(n.text).get("status", "").lower() not in ("done", "cancelled"):
                return True
    return False


def checkInbox(d: Doctor) -> None:
    """Waiting cards (oldest), and inbox/.raw files whose card was processed or filed and that nothing uses."""
    cardsByName, waiting, files = {}, [], set()
    for n in d.readable():
        if n.parts[0] == "inbox" and n.parts[1:2] != [".raw"]:
            head = frontmatter(n.text)
            cardsByName[n.path.name] = head
            t = mtime(n.path)
            waiting.append((head.get("captured", "")[:10] or (f"{date.fromtimestamp(t):%Y-%m-%d}" if t else ""), n.rel))
            if head.get("captured"):
                files.update(n.rel[:n.rel.rindex("/") + 1] + x for x in names.cardFiles(n.text))
    waiting = [w for w in waiting if w[1] not in files]  # a captured .md and its card are one
    if waiting:
        oldest = min((w for w in waiting if w[0]), default=("",))[0] or "unknown"
        level = "warn" if oldest != "unknown" and oldest < ago(d.today, INBOX_OLD_DAYS) else "remind"
        d.add(level, f"inbox: {len(waiting)} waiting, oldest from {oldest} (say 'process my inbox')")
    def cardOf(raw: Note) -> dict | None:  # by its `card:`: a card may have more than one raw file
        link = re.search(r"\[\[([^\[\]|#]+)", frontmatter(raw.text or "").get("card", ""))
        return cardsByName.get(link[1].strip() + ".md" if link else raw.path.name) or cardsByName.get(raw.path.name)
    done = [n.rel for n in d.notes() if n.parts[:2] == ["inbox", ".raw"] and len(n.parts) == 3
            and n.path.name != ".gitkeep"
            and (cardOf(n) is None or cardOf(n).get("status") == "processed")
            and not rawInUse(d, n)]
    if done:
        d.add("remind", f"inbox/.raw: {len(done)} raw captures whose card was processed or filed and no usedIn note "
                      f"is still open: {short(done)} (not needed anymore: brain trash them)")


def checkKnowledge(d: Doctor) -> None:
    index = d.note("knowledge/index.md")
    if not index or index.text is None:
        return
    listed = {t.split("|")[0].split("#")[0].strip().rstrip("\\").strip().lower().removesuffix(".md").rsplit("/", 1)[-1]
              for t in WIKILINK.findall(index.text)}
    concept = [n for n in d.notes() if n.parts[0] == "knowledge" and n.path.suffix.lower() == ".md" and n.rel != index.rel
               and not n.private and not CONFLICT_NAME.search(n.path.name)]  # private/: counted by checkPrivate only, never named
    if missing := [n.rel for n in concept if n.path.stem.lower() not in listed]:
        d.add("warn", f"knowledge/index.md misses {len(missing)} notes: {short(missing)} (one line each: "
                      "- [[noteName]]: what it is)")
    limit = (d.today - timedelta(days=KNOWLEDGE_STALE_DAYS)).toordinal()
    if old := [n.rel for n in concept if (t := mtime(n.path)) is not None and date.fromtimestamp(t).toordinal() < limit]:
        d.add("info", f"knowledge: {len(old)} notes untouched for over {KNOWLEDGE_STALE_DAYS} days: {short(old)} "
                      "(still true?)")


def checkLongNotes(d: Doctor) -> None:
    long = [f"{n.rel} ({len(n.text)})" for n in d.readable() if len(n.text) > LONG_NOTE_CHARS
            and n.parts[0] != "memory"]  # memory files: checkContext
    if long:
        d.add("info", f"{len(long)} notes over {LONG_NOTE_CHARS} chars (split them?): {short(long)}")


def checkGraph(d: Doctor) -> None:
    """Orphans (notes in projects, knowledge, resources, areas with no link in or out) and near duplicates (two notes
    that share at least DUP_PARAGRAPHS long paragraphs word for word, or half of the shorter one's)."""
    from links import auto  # noqa: PLC0415
    lone = auto.orphans(d.brain)
    if lone:
        d.add("info", f"{len(lone)} notes without any link: {short(lone)} (brain related --all links notes about the "
                      "same things; it also runs after each session)")
    seen: dict[str, str] = {}
    counts: dict[tuple[str, str], int] = {}
    sizes: dict[str, int] = {}
    for n in d.readable():
        if not auto.inScope(n.rel) or names.copyOf(n.rel):
            continue
        paras = {" ".join(p.split()).lower() for p in re.split(r"\n\s*\n", auto.outside(n.text))}
        paras = {p for p in paras if len(p) >= DUP_MIN_CHARS}
        sizes[n.rel] = len(paras)
        for p in paras:
            other = seen.setdefault(p, n.rel)
            if other != n.rel:
                key = (other, n.rel)
                counts[key] = counts.get(key, 0) + 1
    dups = [f"{a} ~ {b}" for (a, b), c in sorted(counts.items())
            if c >= DUP_PARAGRAPHS or c * 2 >= max(1, min(sizes[a], sizes[b]))]
    if dups:
        d.add("info", f"{len(dups)} pairs of notes repeat each other: {short(dups)} (merge into one, link the other?)")


def resolver(d: Doctor):
    """Obsidian's rule for [[target]]: exact path from the brain root, then a unique path suffix (bare name =
    file name anywhere), then relative to the linking note; no extension means .md. Case-insensitive."""
    rels = {n.rel.lower() for n in d.notes()}
    byName: dict[str, list[str]] = {}
    for r in rels:
        byName.setdefault(r.rsplit("/", 1)[-1], []).append(r)

    def exists(target: str, source: str) -> bool:
        t = target.replace("\\", "/").strip().lstrip("/").lower()
        for cand in (t, t + ".md"):
            if cand in rels or any(r.endswith("/" + cand) for r in byName.get(cand.rsplit("/", 1)[-1], [])):
                return True
            if posixpath.normpath(posixpath.join(posixpath.dirname(source.lower()), cand)) in rels:
                return True
        return False
    return exists


def shown(target: str) -> str:
    """A link target for a message; one that goes into a private/ folder is not named."""
    return "(a private/ path)" if "private" in target.replace("\\", "/").lower().split("/") else target


def brokenLinks(file: Path, text: str, rel: str, exists) -> tuple[list[str], list[str]]:
    """(broken, planned): planned = [[name]] without a folder or file type whose note does not exist yet
    (Obsidian creates it on click); broken = every other link that resolves to nothing."""
    broken, planned = [], []
    text = withoutCode(text)  # examples in code are not links
    for inner in WIKILINK.findall(text):
        target = inner.split("|", 1)[0].split("#", 1)[0].strip().rstrip("\\").strip()  # [[a\|b]] in a table
        if not target or exists(target, rel):  # [[#heading]]: same note
            continue
        bare = "/" not in target.replace("\\", "/") and posixpath.splitext(target)[1].lower() in ("", ".md")
        (planned if bare else broken).append(f"{rel}: [[{shown(target)}]]")
    for target in MDLINK.findall(text):
        target = target[1:-1] if target.startswith("<") else target
        if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
            continue
        path = unquote(target.split("#", 1)[0]).strip()
        if path and not (file.parent / path).exists() and not exists(path, rel):  # Obsidian also finds it by name
            broken.append(f"{rel}: ({shown(target)})")
    return broken, planned


def bareTargets(text: str) -> list[str]:
    """[[name]] targets without a folder (the ones a name clash can mislead), outside code."""
    out = []
    for inner in WIKILINK.findall(withoutCode(text)):
        target = inner.split("|", 1)[0].split("#", 1)[0].strip().rstrip("\\").strip()
        if target and "/" not in target.replace("\\", "/"):
            out.append(target[:-3] if target.lower().endswith(".md") else target)
    return out


def checkBrokenLinks(d: Doctor) -> None:
    """Notes (not private/, trash/, inbox/.raw/, templates/: placeholders like [[{{date}}]]), AGENTS.md and the
    brain skills. One item per kind, not one per link: broken (warn) and not created yet (info)."""
    exists = resolver(d)
    broken, planned = [], []
    files = [(n.path, n.text, n.rel) for n in d.readable() if n.parts[:2] != ["inbox", ".raw"]
             and n.parts[0] != "templates"]
    for f in [d.brain / "AGENTS.md", *sorted((d.brain / ".claude" / "skills").glob("*/SKILL.md"))]:
        if f.is_file():
            files.append((f, fsUtil.readText(f), f.relative_to(d.brain).as_posix()))
    for path, text, rel in files:
        b, p = brokenLinks(path, text, rel, exists)
        broken += b
        planned += p
    notes = lambda items: len({i.split(": ", 1)[0] for i in items})  # noqa: E731
    byName: dict[str, int] = {}
    for n in d.notes():  # raw captures share their card's name, templates are no target, trash/private are gone
        if not n.private and n.path.suffix.lower() == ".md" and n.parts[:2] != ["inbox", ".raw"] \
                and n.parts[0] not in ("templates", "trash"):
            byName[n.path.stem.lower()] = byName.get(n.path.stem.lower(), 0) + 1
    rootFiles = {n.rel.lower() for n in d.notes() if "/" not in n.rel}  # [[x]] is exact for a root x.md
    ambiguous = sorted({t for _, text, _ in files for t in bareTargets(text) if byName.get(t.lower(), 0) > 1
                        and t.lower() + ".md" not in rootFiles})
    if ambiguous:  # [[README]] with two README.md files: Obsidian picks one, the agent may read the other
        d.add("info", f"{len(ambiguous)} link names match several notes (give the notes unique names): "
                      f"{short([f'[[{t}]]' for t in ambiguous])}")
    if broken:
        d.add("warn", f"{len(broken)} broken links in {notes(broken)} notes: {short(broken)}")
    if planned:
        d.add("info", f"{len(planned)} links to notes not created yet in {notes(planned)} notes: {short(planned)}")


def checkPrivate(d: Doctor) -> None:
    """private/: count only; names and content never reach the agent, secrets are allowed there."""
    if n := sum(1 for x in d.notes() if x.private and x.path.name != ".gitkeep"):
        d.add("info", f"{n} private files (skipped)")


def checkSync(d: Doctor) -> None:
    """brain sync (optional): last error, unpushed work, the service, sync warnings (this machine, other machines,
    Drive backup). Silent when off."""
    from sync import sync as syncCore  # noqa: PLC0415
    try:
        if not syncCore.enabled(d.brain):
            return
    except syncCore.ConfigUnreadable as e:
        d.add("warn", f"brain sync: {e}")
        return
    st = syncCore.state(d.brain)
    if err := st.get("lastError"):
        d.add("warn", f"brain sync: last error {err.get('time')}: {err.get('message')} (brain sync status)")
    try:
        pending = syncCore.ahead(d.brain)
    except Exception:
        pending = 0
    lastPush = st.get("lastPush") or 0
    if pending and datetime.now().timestamp() - lastPush > 2 * 86400:
        d.add("warn", "brain sync: local work not pushed for over 2 days (brain sync now)")
    for w in syncCore.warnings(d.brain):  # the service, this and other machines, the Drive backup
        d.add("warn", w["text"])
    if out := syncCore.leftOut(d.brain):
        d.add("warn", f"brain sync: {len(out)} notes stay only on this machine, a .gitignore beside them says so (a downloaded "
                      f"project?): {short([fsUtil.inWords(rel) for rel in out])}")


def checkFeatures(d: Doctor) -> None:
    """The parts the user switched on (core/features.py) say themselves what is wrong."""
    from core import features  # noqa: PLC0415
    for name in features.on(d.brain):
        for text in getattr(features.module(name), "problems", lambda _: [])(d.brain):
            d.add("warn", text)


def checkUpdate(d: Doctor) -> None:
    if found := update.health(d.brain, d.today):
        d.add(*found)


def checkHotkey(d: Doctor) -> None:
    from capture import hotkey  # noqa: PLC0415
    for message, fix in hotkey.problems(d.brain):
        d.repair(message, fix)


CHECKS = [("structure", checkStructure), ("system", checkSystem), ("settings", checkSettings), ("unreadable", checkUnreadable),
          ("hooks", checkHooks), ("manifest", checkManifest), ("temps", checkTemps), ("links", checkLinks),
          ("context", checkContext), ("cards", checkCards), ("thresholds", checkThresholds),
          ("conflicts", checkConflicts), ("secrets", checkSecrets), ("names", checkNames),
          ("noteFields", checkNoteFields), ("inbox", checkInbox), ("knowledge", checkKnowledge),
          ("longNotes", checkLongNotes), ("brokenLinks", checkBrokenLinks), ("graph", checkGraph), ("private", checkPrivate), ("sync", checkSync), ("features", checkFeatures),
          ("update", checkUpdate), ("hotkey", checkHotkey)]


def collect(brain: Path, fix: bool = False, today: date | None = None) -> list[dict]:
    """All items {check, level, message}; level: error, warn, fixable, fixed, info. A crashing check is one warn item."""
    d = Doctor(brain, fix, today or date.today())
    for name, fn in CHECKS:
        d.current = name
        try:
            fn(d)
        except Exception as e:  # one broken check never stops the others
            d.add("warn", f"check {name} failed ({type(e).__name__}); its part is not checked")
    return d.items


def check(brain: Path, fix: bool = False, today: date | None = None) -> list[tuple[str, str]]:
    """(level, message) pairs of collect()."""
    return [(i["level"], i["message"]) for i in collect(brain, fix, today)]


def headline(items: list[dict]) -> str:
    n = sum(1 for i in items if i["level"] in NEED)
    return "All fine" if not n else f"{n} item{'s' * (n != 1)} need{'s' * (n == 1)} you"


def run(brain: Path, fix: bool, showAll: bool = False, asJson: bool = False) -> int:
    items = sorted(collect(brain, fix), key=lambda i: ORDER.index(i["level"]))  # stable: check order within a level
    count = {lv: sum(1 for i in items if i["level"] == lv) for lv in ORDER}
    if asJson:
        print(json.dumps({"brain": str(brain), "headline": headline(items), "needYou": sum(count[lv] for lv in NEED),
                          "counts": count, "items": items}, indent=1, ensure_ascii=False))
        return 1 if count["error"] else 0
    need = [i for i in items if i["level"] in NEED]
    print(headline(items))
    later = [i for i in items if i["level"] in ("fixed", "remind")]
    for i in items if showAll else need[:SHOW]:
        print(f"{i['level']:8} {i['message']}")
    if not showAll:
        if len(need) > SHOW:
            print(f"+{len(need) - SHOW} more (brain doctor --all)")
        for i in later:
            print(f"{i['level']:8} {i['message']}")
    print(f"summary: {count['error']} errors, {count['warn']} warnings, {count['fixable']} fixable, "
          f"{count['fixed']} fixed, {count['remind']} reminders, {count['info']} info"
          f"{'' if showAll else ' (--all shows them)'}"
          + (" (run brain doctor --fix)" if count["fixable"] else "") + f"; brain: {brain}")
    return 1 if count["error"] else 0
