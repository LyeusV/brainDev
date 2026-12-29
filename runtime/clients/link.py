"""brain link / unlink / links: use the brain from other project folders.

Per agent, link writes only (paths in the project):
- claude:      .claude/settings.local.json  SessionStart, UserPromptSubmit, Stop, SessionEnd, PreToolUse (brain undo) hooks, brain in
                                            additionalDirectories, a question before private/ (askRule)
- codex:       .codex/hooks.json            SessionStart, UserPromptSubmit, Stop, SessionEnd hooks
               .codex/config.toml           marked block: brain in sandbox_workspace_write.writable_roots
- antigravity: .agents/hooks.json           SessionStart + Stop hooks under the "brain" key
plus .git/info/exclude (marked lines) for those files when the project is a git repo,
and %LOCALAPPDATA%/brain/links.json (list of links, disposable, see K6).
A file tracked by git is a team file: that agent is skipped and nothing is changed for it.
One project, one brain: linking it to another brain takes the first one's link away.
unlink removes exactly what link added. links.json remembers each file as it was (Record): one nobody touched since comes back
byte for byte; from a file changed meanwhile only our entries go. Without that memory: also empty files and folders go.
Files are the user's: a symlinked file is refused, and a change touches only our entries (core/jsonEdit.py).
Guards (link, unlink, doctor --fix and deploy through refresh):
- a JSON file that does not parse, is not an object or has an unexpected hooks layout is never changed: that
  agent is skipped with a message (Skip).
- only our entries change: handlers whose command runs a script in <brain>/.brain/ (path compared without case
  and slash differences), the brain in additionalDirectories, askRule, the "brain" key (Antigravity; refused if it holds something
  that is not brain's), the marked TOML block. User entries keep their order; ours stay where they were.
- no change, no write.
- backup: before a file that holds user entries changes, it is copied to <file>.bak next to it (one per file; the file as it was
  before brain, overwritten when the user changed it since; added to .git/info/exclude with the file). Files holding only our
  entries get none.
- link refuses the root of a drive, the home folder, the brain, a folder inside it and a folder holding it.
refresh (doctor --fix, deploy) only rewrites the command of our handlers that are still there: it never adds back
what the user removed (a hook, the brain in additionalDirectories, the config.toml block). The one addition:
a hook event (or a question: ASK, ASK_SEARCH) that link began writing after the link was made (HOOK_SET, addNewHooks), once.
"""

import copy
import hashlib
import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path

from clients import agents, hookFile
from clients.hookFile import Skip
from core import features, fsUtil, lock, paths

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # the sync service has no console: each git would open a terminal
SETTINGS = Path(".claude") / "settings.local.json"
CODEX_HOOKS = Path(".codex") / "hooks.json"
CODEX_CONFIG = Path(".codex") / "config.toml"
AGY_HOOKS = Path(".agents") / "hooks.json"
FILES = {"claude": [SETTINGS], "codex": [CODEX_HOOKS, CODEX_CONFIG], "antigravity": [AGY_HOOKS]}
EXCLUDE_MARK = "# added by brain link"
TOML_START, TOML_END = "# added by brain link", "# end brain link"
# the user's config already sets this table: [sandbox_workspace_write], a dotted key or an inline table
SANDBOX_TABLE = re.compile(r"^\s*(?:\[\s*)?[\"']?sandbox_workspace_write\b", re.M)
LINKS_FILE = paths.DATA_DIR / "links.json"
# Bump HOOK_SET when link starts writing a new hook event (NEW_EVENTS: set -> agent -> events). links.json keeps the
# set of each link (none: 1); doctor --fix adds the newer events once (addNewHooks), so a hook the user removes later
# is never added back.
HOOK_SET = 5
ASK, ASK_SEARCH = "question before private/", "question before search --private"  # no hooks: askRule
NEW_EVENTS = {2: {"claude": ["UserPromptSubmit"], "codex": ["UserPromptSubmit"]},
              3: {"claude": ["SessionEnd"], "codex": ["SessionEnd"]},  # brain sync push at session end
              4: {"claude": [ASK]}, 5: {"claude": [ASK_SEARCH]}}


def hookCommands(brain: Path, name: str) -> dict:
    """Claude hook commands for a linked project."""
    return {e: g[0]["hooks"][0]["command"] for e, g in agents.claudeHooks(brain, name).items()}


def isOurs(command, brain: Path) -> bool:
    return hookFile.runs(command, brain)


def ourHandler(h, brain: Path) -> bool:
    return isinstance(h, dict) and isOurs(h.get("command"), brain)


def featureHandler(h, brain: Path) -> bool:
    """The handler that a switched-on feature adds (hooks/asks.py); not a command of the user that runs another script of this brain."""
    return ourHandler(h, brain) and str(hookFile.script(h.get("command"))).endswith("/hooks/asks.py")


def brainHook(brain: Path):
    """For link: a hook of brain, whichever brain put it there, or anything that runs a script of this one."""
    return lambda command: hookFile.isHook(command) or isOurs(command, brain)


def allHandlers(events) -> list:
    """The handlers of a checked hook value: Claude/Codex groups, or Antigravity's plain lists."""
    return [h for groups in (events or {}).values() for g in groups if isinstance(g, dict)
            for h in (g["hooks"] if "hooks" in g else [g]) if isinstance(h, dict)]


def otherBrains(handlers: list, brain: Path) -> list[Path]:
    """Other brains whose hooks are among the handlers."""
    found = [hookFile.brainOf(h.get("command")) for h in handlers]
    return list(dict.fromkeys(b for b in found if b and not samePath(str(b), brain)))


def samePath(a, b: Path) -> bool:
    return isinstance(a, str) and bool(a) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


# ---- links.json and doctor reads ----

def readJson(path: Path) -> dict:
    """Raises ValueError for broken JSON."""
    if not path.is_file():
        return {}
    text = fsUtil.readText(path).strip()
    return json.loads(text) if text else {}


def writeJson(path: Path, data: dict) -> None:
    fsUtil.atomicWrite(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


# ---- the project's files ----

def digest(data: bytes | None) -> str:
    return hashlib.sha256(data or b"").hexdigest()


def backupPath(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def removeEmptyDir(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError:
        pass  # not empty or missing


class Record:
    """links.json, one link: how each file was before brain changed it, for unlink.
    files: {file: {"now": sha256 of the file as brain left it, "was": its text, None (no file) or {"bak": sha256 of the .bak}}},
    folders: the ones brain made. A link made before 0.26.0 has neither: known is False."""

    def __init__(self, project: Path, info: dict):
        self.project, self.known = project, isinstance(info.get("files"), dict)
        self.files = info["files"] if self.known else {}
        self.folders = info["folders"] if isinstance(info.get("folders"), list) else []

    def save(self, info: dict) -> None:
        info["files"], info["folders"], self.known = self.files, self.folders, True

    def put(self, rel: Path, new: str, users: bool, clean: bool) -> None:
        """Write our file. users: it holds something of the user; clean: nothing of brain's was in it."""
        path, key = self.project / rel, rel.as_posix()
        old = path.read_bytes() if path.is_file() else None
        info = self.files.get(key)
        if not isinstance(info, dict) or info.get("now") != digest(old):  # not as brain left it: the user's own state
            if users and (clean or not backupPath(path).exists()):  # never over the copy from before brain
                fsUtil.copyFile(path, backupPath(path))
            info = {"was": {"bak": digest(old)} if users else None if old is None else old.decode("utf-8")} if clean else None
        if not path.parent.is_dir():
            self.folders.append(rel.parent.as_posix())
        fsUtil.atomicWrite(path, new.encode("utf-8"))
        if info:
            self.files[key] = {**info, "now": digest(path.read_bytes())}
        elif key in self.files:  # changed by the user since: only what was there before brain is still worth knowing
            self.files[key]["now"] = ""

    def putBack(self, rel: Path) -> bool:
        """The file as it was before brain, if nobody changed it since. False: our entries must be taken out."""
        path, info = self.project / rel, self.files.get(rel.as_posix())
        if not isinstance(info, dict) or not path.is_file() or digest(path.read_bytes()) != info.get("now"):
            return False
        was = info.get("was")
        if isinstance(was, dict):
            bak = backupPath(path)
            if not bak.is_file() or digest(bak.read_bytes()) != was.get("bak"):
                return False
            fsUtil.replace(bak, path)
        elif was is None:
            path.unlink()
        else:
            fsUtil.atomicWrite(path, was.encode("utf-8"))
        return True

    def keepsEmpty(self, rel: Path) -> bool:
        """The file was there before brain, so it stays when nothing is left in it."""
        info = self.files.get(rel.as_posix())
        return isinstance(info, dict) and info.get("was") is not None

    def drop(self, rel: Path) -> None:
        (self.project / rel).unlink()

    def tidy(self) -> None:
        for rel in {r.parent.as_posix() for rels in FILES.values() for r in rels}:
            if not self.known or rel in self.folders:
                removeEmptyDir(self.project / rel)


def loadJson(project: Path, rel: Path) -> tuple[dict, str]:
    return hookFile.load(project / rel, rel.as_posix())


def checkHooks(hooks, rel: Path) -> None:
    hookFile.checkHooks(hooks, rel.as_posix())


def editJson(record: Record, rel: Path, change, strip) -> None:
    """Apply change(data) -> data to a project JSON file. No change, no write. strip(data) -> data without ours."""
    data, text = loadJson(record.project, rel)
    after = change(copy.deepcopy(data))
    if after == data:
        return
    rest = strip(copy.deepcopy(data))
    record.put(rel, hookFile.patch(text, after), bool(rest), rest == data)


def takeOut(record: Record, rel: Path, change) -> None:
    """unlink: the file as it was before brain, or change(data) -> data without ours; a file left empty by that goes."""
    data, text = loadJson(record.project, rel)
    after = change(copy.deepcopy(data))
    if after == data or record.putBack(rel):
        return
    if after or record.keepsEmpty(rel):
        record.put(rel, hookFile.patch(text, after), bool(after), False)
    else:
        record.drop(rel)


# ---- claude ----

def checkClaude(settings: dict, rel: Path = SETTINGS) -> None:
    checkHooks(settings.get("hooks"), rel)
    perms = settings.get("permissions", {})
    if not isinstance(perms, dict) or not isinstance(perms.get("additionalDirectories", []), list):
        raise Skip(f'{rel.as_posix()} has an unexpected "permissions" layout')


def stripHooks(data: dict, mine) -> dict:
    """Without our handlers (mine(command)); a "hooks" left empty by that goes (one that was empty already is the user's)."""
    if isinstance(data.get("hooks"), dict) and data["hooks"]:
        hookFile.place(data["hooks"], mine, {})
        if not data["hooks"]:
            del data["hooks"]
    return data


def removeOurs(settings: dict, brain: Path, mine=None) -> dict:
    """Remove our hooks and directory from a Claude settings dict; drop containers left empty by that."""
    stripHooks(settings, mine or (lambda c: isOurs(c, brain)))
    perms = settings.get("permissions")
    if isinstance(perms, dict) and perms.get("additionalDirectories"):
        perms["additionalDirectories"] = [d for d in perms["additionalDirectories"] if not samePath(d, brain)]
        if not perms["additionalDirectories"]:
            del perms["additionalDirectories"]
        if not perms:
            del settings["permissions"]
    return agents.withAsk(settings, [], askRule(brain))


def askRule(brain: Path) -> list[str]:
    """Claude asks the user before it opens a file in the brain's private/, and before a search there (agents.ASK is for the brain's
    own folder)."""
    path = brain.as_posix()
    return [f"Read({f'//{path[0].lower()}{path[2:]}' if path[1:2] == ':' else f'/{path}'}/**/private/**)",
            f"Bash({agents.SEARCH})", f"PowerShell({agents.SEARCH})"]


def removeAll(settings: dict, brain: Path) -> dict:
    """removeOurs for every brain whose hooks are in it."""
    for other in otherBrains(allHandlers(settings.get("hooks")), brain):
        removeOurs(settings, other)
    return removeOurs(settings, brain, brainHook(brain))


def addOurs(settings: dict, brain: Path, name: str) -> dict:
    for other in otherBrains(allHandlers(settings.get("hooks")), brain):
        removeOurs(settings, other)
    settings["hooks"] = settings.get("hooks") or {}
    hookFile.place(settings["hooks"], hookFile.isHook, claudeGroups(brain, name))
    dirs = settings.setdefault("permissions", {}).setdefault("additionalDirectories", [])
    if not any(samePath(d, brain) for d in dirs):
        dirs.append(brain.as_posix())
    return agents.withAsk(settings, askRule(brain), askRule(brain))


def claudeGroups(brain: Path, name: str) -> dict:
    return agents.claudeHooks(brain, name, agents.MATCHERS["PreToolUse"], features.hooks(brain, "claude"))


def linkClaude(record: Record, brain: Path, name: str) -> None:
    def change(data):
        checkClaude(data)
        return addOurs(data, brain, name)
    editJson(record, SETTINGS, change, lambda d: removeAll(d, brain))


def unlinkClaude(record: Record, brain: Path) -> None:
    def change(data):
        checkClaude(data)
        return removeOurs(data, brain)
    takeOut(record, SETTINGS, change)


# ---- codex ----

def tomlBlock(brain: Path) -> str:
    return (f'{TOML_START}\n[sandbox_workspace_write]\nwritable_roots = [{json.dumps(brain.as_posix(), ensure_ascii=False)}]\n'
            f"{TOML_END}\n")


def withoutTomlBlock(text: str) -> str:
    out, skip = [], False
    for line in text.splitlines(keepends=True):
        if line.strip("\ufeff \t\r\n") == TOML_START:
            skip = True
        elif skip and line.strip() == TOML_END:
            skip = False
        elif not skip:
            out.append(line)
    return "".join(out)


def readToml(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8") if path.is_file() else ""
    except UnicodeDecodeError:
        raise Skip(f"{CODEX_CONFIG.as_posix()} is not UTF-8 text") from None


def linkCodex(record: Record, brain: Path, name: str) -> str | None:
    def change(data):
        checkHooks(data.get("hooks"), CODEX_HOOKS)
        data["hooks"] = data.get("hooks") or {}
        hookFile.place(data["hooks"], hookFile.isHook, agents.codexHooks(brain, name))
        return data
    old = readToml(record.project / CODEX_CONFIG)  # Skip here: nothing is written
    editJson(record, CODEX_HOOKS, change, lambda d: stripHooks(d, brainHook(brain)))  # Skip here: config.toml not touched
    text = withoutTomlBlock(old)
    if SANDBOX_TABLE.search(text.lstrip("\ufeff")):
        return (f"note: {CODEX_CONFIG.as_posix()} already has [sandbox_workspace_write]; add "
                f'"{brain.as_posix()}" to its writable_roots yourself so Codex can save to the brain')
    newline = "\r\n" if "\r\n" in old else "\n"
    block = tomlBlock(brain).replace("\n", newline)
    if block in old:
        return None  # block already there: no rewrite
    if text and not text.endswith("\n"):
        text += newline
    record.put(CODEX_CONFIG, text + (newline if text else "") + block, bool(text.strip()), TOML_START not in old)
    return None


def unlinkCodex(record: Record, brain: Path) -> None:
    def change(data):
        checkHooks(data.get("hooks"), CODEX_HOOKS)
        return stripHooks(data, lambda c: isOurs(c, brain))
    old = readToml(record.project / CODEX_CONFIG)
    takeOut(record, CODEX_HOOKS, change)
    if json.dumps(brain.as_posix(), ensure_ascii=False) not in old or TOML_START not in old or record.putBack(CODEX_CONFIG):
        return  # no block, or another brain's
    text = withoutTomlBlock(old).rstrip("\r\n")
    if text.strip() or record.keepsEmpty(CODEX_CONFIG):
        record.put(CODEX_CONFIG, text + ("\r\n" if "\r\n" in old else "\n"), bool(text.strip()), False)
    else:
        record.drop(CODEX_CONFIG)


# ---- antigravity ----

def agyStrip(data: dict, mine) -> dict:
    entry = data.get(agents.AGY_KEY)
    if isinstance(entry, dict) and any(isinstance(h, dict) and mine(h.get("command")) for hs in entry.values()
                                       if isinstance(hs, list) for h in hs):
        del data[agents.AGY_KEY]
    return data


def checkAgy(data: dict) -> None:
    entry = data.get(agents.AGY_KEY)
    if entry is None or entry == {}:
        return
    if not isinstance(entry, dict) or not all(isinstance(hs, list) for hs in entry.values()):
        raise Skip(f'{AGY_HOOKS.as_posix()} has an unexpected "{agents.AGY_KEY}" entry')
    if not any(isinstance(h, dict) and hookFile.isHook(h.get("command")) for hs in entry.values() for h in hs):
        raise Skip(f'{AGY_HOOKS.as_posix()}: its "{agents.AGY_KEY}" entry is not brain\'s')


def linkAgy(record: Record, brain: Path, name: str) -> None:
    def change(data):
        checkAgy(data)
        data[agents.AGY_KEY] = agents.agyHooks(brain, name)
        return data
    editJson(record, AGY_HOOKS, change, lambda d: agyStrip(d, brainHook(brain)))


def unlinkAgy(record: Record, brain: Path) -> None:
    takeOut(record, AGY_HOOKS, lambda d: agyStrip(d, lambda c: isOurs(c, brain)))


# ---- git ----

def git(project: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True, creationflags=NO_WINDOW).returncode


def gitPlace(project: Path) -> tuple[Path, str] | None:
    """(the repo's info/exclude, project's path in the repo: "" or "sub/folder/"); None outside a git repo. The project may
    be a subfolder of a repo or a worktree (its .git is a file)."""
    r = subprocess.run(["git", "-C", str(project), "rev-parse", "--is-inside-work-tree", "--git-path", "info/exclude", "--show-prefix"],
                       capture_output=True, text=True, encoding="utf-8", creationflags=NO_WINDOW)
    lines = r.stdout.split("\n")
    if r.returncode or lines[0] != "true":
        return None
    return Path(os.path.normpath(project / lines[1])), lines[2]


def gitTracked(project: Path, rel: Path) -> bool:
    return git(project, "ls-files", "--error-unmatch", "--", rel.as_posix()) == 0


def gitIgnored(project: Path, rel: Path = SETTINGS) -> bool:
    return git(project, "check-ignore", "-q", "--", rel.as_posix()) == 0


def readExclude(path: Path) -> str:
    return path.read_bytes().decode("utf-8", errors="surrogateescape") if path.is_file() else ""


def writeExclude(path: Path, text: str) -> None:
    fsUtil.atomicWrite(path, text.encode("utf-8", errors="surrogateescape"))


def addExclude(project: Path, rel: Path = SETTINGS) -> bool:
    if not (place := gitPlace(project)) or gitIgnored(project, rel):
        return False
    exclude, prefix = place
    text = readExclude(exclude)
    newline = "\r\n" if "\r\n" in text else "\n"
    ours = f"{EXCLUDE_MARK}{newline}{excludeLine(prefix, rel)}{newline}"
    # a last line without an end stays the last: removeExclude then leaves the file as it was
    writeExclude(exclude, text + ours if not text or text.endswith("\n") else ours + text)
    return True


def excludeLine(prefix: str, rel: Path) -> str:
    """The pattern of one file, from the repo's top folder; letters git would read as a pattern are escaped."""
    return re.sub(r"([\\*?\[])", r"\\\1", prefix) + rel.as_posix()


def removeExclude(project: Path) -> None:
    """Remove the marked line pairs link added for this project; another linked folder of the same repo keeps its own
    (another worktree has the same lines: they stay until the last one is unlinked)."""
    place = gitPlace(project)
    if not place or not place[0].is_file():
        return
    exclude, prefix = place
    if any(gitPlace(Path(p)) == place for p in loadLinks() if p != str(project) and Path(p).is_dir()):
        return
    ours = {excludeLine(prefix, each) for rels in FILES.values() for rel in rels for each in (rel, backupPath(rel))}
    lines, out, n = readExclude(exclude).splitlines(keepends=True), [], 0
    while n < len(lines):
        if lines[n].strip() == EXCLUDE_MARK and "".join(lines[n + 1:n + 2]).strip() in ours:
            n += 2
        else:
            out.append(lines[n])
            n += 1
    if len(out) < len(lines):
        writeExclude(exclude, "".join(out))


# ---- links list ----

def loadLinks(path: Path | None = None) -> dict:
    """links.json is disposable (K6): a broken one, or one of the wrong shape, counts as empty; entries that are not
    an object with a string "brain" are left out."""
    try:
        links = readJson(path or LINKS_FILE)
    except (OSError, ValueError, RecursionError, UnicodeDecodeError):
        return {}
    if not isinstance(links, dict):
        return {}
    return {p: i for p, i in links.items() if isinstance(i, dict) and isinstance(i.get("brain"), str)}


def linksOf(brain: Path, path: Path | None = None) -> dict:
    """Entries of links.json that belong to this brain."""
    return {p: i for p, i in loadLinks(path).items() if samePath(i["brain"], brain)}


def saveLinks(update) -> None:
    """Read, change and write links.json under a lock (two link commands at once keep both entries)."""
    with lock.held(LINKS_FILE.parent, "links"):
        links = loadLinks()
        update(links)
        if links:
            writeJson(LINKS_FILE, links)
        elif LINKS_FILE.exists():
            LINKS_FILE.unlink()
            removeEmptyDir(LINKS_FILE.parent)  # folder may hold other data


# ---- old links (deploy, doctor) ----

def staleFound(project: Path, brain: Path) -> list[tuple[str, str]]:
    """(agent, script) pairs: brain scripts the project's hook files run that are gone (a script that was moved or
    removed in an update). Script relative to .brain/."""
    out = []
    for agent, rels in FILES.items():
        try:
            data, _ = loadJson(project, rels[0])
            checkFile(data, agent)
        except (OSError, Skip):
            continue
        for _, h in ourHandlers(data, agent, brain):
            script = hookFile.script(h["command"])
            pair = (agent, script[len(f"{brain.as_posix()}/.brain/"):])
            if not Path(script).is_file() and pair not in out:
                out.append(pair)
    return out


def staleHooks(project: Path, brain: Path) -> list[str]:
    """Scripts (relative to .brain/) the project's hooks run that are gone."""
    return list(dict.fromkeys(script for _, script in staleFound(project, brain)))


def oldForm(project: Path, brain: Path, name: str) -> bool:
    """A hook of this brain in the project (also in the team's .claude/settings.json) is not written as today."""
    for agent, rel in (("claude", Path(".claude") / "settings.json"), *((a, rels[0]) for a, rels in FILES.items())):
        try:
            data, _ = loadJson(project, rel)
            checkFile(data, agent)
        except (OSError, Skip):
            continue
        if fixCommands(data, brain, name, agent):
            return True
    return False


def groupsFor(brain: Path, name: str, agent: str) -> dict:
    """{event: [group or, Antigravity, handler]} that link writes today for an agent."""
    return claudeGroups(brain, name) if agent == "claude" else agents.codexHooks(brain, name) if agent == "codex" \
        else agents.agyHooks(brain, name)


def ourHandlers(data: dict, agent: str, brain: Path):
    """(event, handler) of our handlers in a checked hook file."""
    events = data.get(agents.AGY_KEY if agent == "antigravity" else "hooks") or {}
    for event, groups in events.items():
        for group in groups:
            for h in [group] if agent == "antigravity" else group.get("hooks", []):
                if ourHandler(h, brain):
                    yield event, h


def fixCommands(data: dict, brain: Path, name: str, agent: str) -> bool:
    """Replace the command of our handlers that differ from today's (old script path, an older form) in place.
    Handlers of events link does not write, and those of the user that run another script of the brain, are left alone.
    True if anything changed."""
    want, changed = groupsFor(brain, name, agent), False
    for event, h in ourHandlers(data, agent, brain):
        if event not in want or not hookFile.isHook(h["command"]):
            continue
        new = want[event][0] if agent == "antigravity" else want[event][0]["hooks"][0]
        for key in ("command", "commandWindows"):
            if key in h and h[key] != new["command"]:
                h[key], changed = new["command"], True
    return changed


def checkFile(data: dict, agent: str) -> None:
    if agent == "claude":
        checkClaude(data)
    elif agent == "codex":
        checkHooks(data.get("hooks"), CODEX_HOOKS)
    else:
        checkAgy(data)


def strip(data: dict, agent: str, brain: Path) -> dict:
    mine = lambda c: isOurs(c, brain)  # noqa: E731
    return removeOurs(data, brain) if agent == "claude" else stripHooks(data, mine) if agent == "codex" else agyStrip(data, mine)


def excludeFiles(project: Path, agent: str) -> list[str]:
    """Add the agent's files (and their .bak) that exist to .git/info/exclude; returns what was added."""
    added = []
    for rel in FILES[agent]:
        for each in (rel, backupPath(rel)):
            if (project / each).exists() and addExclude(project, each):
                added.append(each.as_posix())
    return added


def editLinked(project: Path, brain: Path, agent: str, edit, dry: bool) -> str:
    """edit(data) -> changed on the hook file of an agent that is linked, with link's guards (git tracked file, Skip) and backup.
    "changed" (dry: would change), "same" or "blocked"."""
    rel = FILES[agent][0]

    def change(data):
        checkFile(data, agent)
        edit(data)
        return data
    record = Record(project, loadLinks().get(str(project), {}))
    try:
        data, _ = loadJson(project, rel)
        if change(copy.deepcopy(data)) == data:
            return "same"
        if any(gitTracked(project, each) for each in FILES[agent]):
            return "blocked"
        if dry:
            return "changed"
        editJson(record, rel, change, lambda d: strip(d, agent, brain))
    except (OSError, Skip, fsUtil.WriteRefused):
        return "blocked"
    excludeFiles(project, agent)
    if record.known:
        saveLinks(lambda links: record.save(links[str(project)]) if str(project) in links else None)
    return "changed"


def rewriteHooks(project: Path, brain: Path, name: str, agentList: list[str], dry: bool = False) -> list[str]:
    """Bring only the commands of our existing handlers up to date (fixCommands); never adds a hook, directory or block
    back. Returns the agents whose hook file changed (dry: would change)."""
    return [a for a in agentList if a in FILES
            and editLinked(project, brain, a, lambda d, a=a: fixCommands(d, brain, name, a), dry) == "changed"]


def newEvents(info: dict, agent: str) -> list[str]:
    """Hook events link writes today for agent that a link of an older HOOK_SET (links.json entry) lacks."""
    have = info.get("hookSet")
    have = have if isinstance(have, int) and not isinstance(have, bool) else 1
    return [e for v, per in sorted(NEW_EVENTS.items()) if v > have for e in per.get(agent, [])]


def addEvents(data: dict, brain: Path, name: str, agent: str, events: list[str]) -> bool:
    """Add our handler for each event that has none of ours, only to a file that still runs our other hooks (the
    agent is still linked). Claude/Codex layout, checked by checkFile. True if anything was added."""
    if agent not in ("claude", "codex") or not any(True for _ in ourHandlers(data, agent, brain)):
        return False
    groups, hooks, changed = groupsFor(brain, name, agent), data.setdefault("hooks", {}), False
    if rules := [r for r in askRule(brain) if (ASK if r.startswith("Read(") else ASK_SEARCH) in events]:
        before = data.get("permissions")
        changed = agents.withAsk(data, rules, rules).get("permissions") != before
    for event in events:
        ours = featureHandler if event in features.hookEvents(agent) else ourHandler
        if event in groups and not any(ours(h, brain) for g in hooks.get(event, []) for h in g.get("hooks", [])):
            hooks.setdefault(event, []).extend(copy.deepcopy(groups[event]))
            changed = True
    return changed


def addNewHooks(project: Path, brain: Path, name: str, pending: dict, dry: bool = False) -> tuple[list[str], list[str]]:
    """For links older than HOOK_SET: add the new events (pending: agent -> events). Returns (agents changed or, dry, that
    would change; agents that cannot be changed safely)."""
    found = {agent: editLinked(project, brain, agent, lambda d, a=agent, e=events: addEvents(d, brain, name, a, e), dry)
             for agent, events in pending.items() if agent in FILES}
    return [a for a, r in found.items() if r == "changed"], [a for a, r in found.items() if r == "blocked"]


def followFeatures(brain: Path) -> list[str]:
    """The hook events of the features (core/features.py) in every linked project: there while the feature is on, gone when not. Returns
    the projects where that could not be done now (the folder is not there, the file is read-only, tracked by git or damaged)."""
    left = []
    for project, info in linksOf(brain).items():
        if not Path(project).is_dir():
            left.append(project)
            continue
        name = linkName(project, info)
        for agent in ("claude", "codex"):
            want = list(features.hooks(brain, agent))
            gone = features.hookEvents(agent) - set(want)

            def change(data, agent=agent, want=want, gone=gone) -> None:
                addEvents(data, brain, name, agent, want)
                hooks = data.get("hooks") or {}
                for event in gone & set(hooks):
                    hooks[event] = [now for g in hooks[event] for mine in [[h for h in g.get("hooks", []) if featureHandler(h, brain)]]
                                    for now in [{**g, "hooks": [h for h in g["hooks"] if h not in mine]} if mine else g] if not mine or now["hooks"]]
                    if not hooks[event]:
                        del hooks[event]
            try:
                done = editLinked(Path(project), brain, agent, change, False)
            except Exception:  # noqa: BLE001  one odd file does not stop the other projects
                done = "blocked"
            if done == "blocked" and project not in left:
                left.append(project)
    return left


def linkName(project: str, info: dict) -> str:
    return info["name"] if isinstance(info.get("name"), str) and info["name"] else Path(project).name


def refresh(brain: Path) -> list[str]:
    """deploy: the hook commands of every linked project in today's form (K24). A project that is not reachable now is found by
    doctor when it is back. Returns lines for the user."""
    out = []
    for project, info in linksOf(brain).items():
        if Path(project).is_dir() and (done := rewriteHooks(Path(project), brain, linkName(project, info), list(FILES))):
            out.append(f"linked project {project}: brain's hooks brought up to date ({', '.join(done)})")
    return out


def afterNewCode(brain: Path) -> list[str]:
    """Sync brought a new version of brain from the machine that was updated: what deploy does there outside git, here. The
    brain's own hook files only when this machine has them and they name this place (in a container the same folder has
    another path)."""
    return ownFiles(brain) + refresh(brain)


def ownFiles(brain: Path) -> list[str]:
    """The brain's own hook files in today's form, those that this machine has and that name this place."""
    out, damaged = [], agents.unreadable(brain)
    for rel in agents.fresh(brain):
        if rel not in damaged and (brain / rel).is_file():
            data, _ = hookFile.load(brain / rel, rel)
            found = [b for h in allHandlers(data.get(agents.AGY_KEY if rel == agents.AGY else "hooks")) if (b := hookFile.brainOf(h.get("command")))]
            if found and all(str(b).startswith("$") or samePath(str(b), brain) for b in found):
                out += agents.writeBrainFiles(brain, [rel])
    return out


# ---- commands ----

def refused(project: Path, brain: Path, home: Path | None = None) -> str | None:
    """Why project must not be linked, or None. Paths are compared with links and junctions resolved."""
    real = lambda p: os.path.normcase(os.path.realpath(p))  # noqa: E731
    p, b = real(project), real(brain)
    home = home or Path.home()
    if Path(p).parent == Path(p):
        return "it is the root of a drive"
    if p == real(home) or sameFile(project, home):
        return "it is your home folder"
    if p == b:
        return "it is the brain itself (the brain needs no link)"
    if Path(b) in Path(p).parents:
        return "it is inside the brain (the brain needs no link)"
    if Path(p) in Path(b).parents:
        return "it holds the brain (its agents would see the brain as a project folder)"
    return None


def sameFile(a: Path, b: Path) -> bool:
    """Same folder by volume and file id (catches other spellings, e.g. \\\\localhost\\c$\\...)."""
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


def linkAgent(record: Record, brain: Path, name: str, agent: str) -> str | None:
    """Link one agent; returns a note for the user. Raises Skip before writing anything if a file is not safe."""
    if agent == "claude":
        linkClaude(record, brain, name)
    elif agent == "codex":
        return linkCodex(record, brain, name)
    else:
        linkAgy(record, brain, name)
    return None


def link(project: Path, brain: Path, name: str | None, agentList: list[str] | None = None) -> None:
    info = loadLinks().get(str(project), {})
    if info and not samePath(info["brain"], brain):
        print(f"{project} was linked to the brain {info['brain']}; a project has one brain, so that link goes")
        if not unlink(project, Path(info["brain"])):
            print("nothing linked")
            return
        name = name or (info.get("name") if isGone(info) else None)  # the brain was moved: the project keeps its name
        info = {}
    name = name or info.get("name") or project.name  # linked again: under the name it has
    if agentList:  # one more agent: the ones linked before stay, all under the same name
        agentList = [a for a in agents.AGENTS if a in agentList or a in info.get("agents", [])]
    record, done, others, relink = Record(project, info), [], [], bool(info)
    for agent in agentList or agents.AGENTS:
        tracked = [rel for rel in FILES[agent] if gitTracked(project, rel)]
        if tracked:
            print(f"skipped {agent}: {', '.join(r.as_posix() for r in tracked)} is tracked by git "
                  "(a team file); not changed")
            continue
        try:
            data, _ = loadJson(project, FILES[agent][0])
            checkFile(data, agent)
            handlers = allHandlers(data.get(agents.AGY_KEY if agent == "antigravity" else "hooks"))
            others += otherBrains(handlers, brain)
            relink = relink or any(hookFile.isHook(h.get("command")) for h in handlers)
            note = linkAgent(record, brain, name, agent)
        except Skip as e:
            print(f"skipped {agent}: {e}; not changed (fix or remove it, then link again)")
            continue
        for each in excludeFiles(project, agent):
            print(f"added {each} to .git/info/exclude")
        if note:
            print(note)
        done.append(agent)
    for other in dict.fromkeys(others):
        print(f"took out the hooks of another brain ({other}): a project has one brain")
    if not done:
        print("nothing linked")
        return
    entry = {"brain": str(brain), "name": name, "agents": done, "linked": f"{datetime.now():%Y-%m-%d %H:%M}", "hookSet": HOOK_SET}
    if record.known or not relink:  # a link of an older version, a lost links.json: what was there before is not known
        record.save(entry)
    saveLinks(lambda links: links.update({str(project): entry}))
    print(f"linked {project} -> {brain} (project name: {name}; agents: {', '.join(done)})")
    if same := [p for p, i in linksOf(brain).items() if p != str(project) and str(i.get("name")).lower() == name.lower()]:
        print(f"note: {same[0]} is linked under this name too: both use projects/{name}/. To keep them apart: brain link --name <other name>")
    print("open a new session in the project. Codex: trust the hooks once with /hooks.")


def unlink(project: Path, brain: Path) -> bool:
    """False: something of the brain is still in the project's files."""
    info = loadLinks().get(str(project), {})
    gone = Path(info["brain"]) if info and isGone(info) else None  # the brain was moved: its hooks still name the old place
    mine = not info or gone or samePath(info["brain"], brain)  # else the project belongs to another brain now: only our leftovers go
    record, skipped = Record(project, info if mine else {"files": {}}), []
    for agent, undo in (("claude", unlinkClaude), ("codex", unlinkCodex), ("antigravity", unlinkAgy)):
        try:
            for each in (gone, brain) if gone else (brain,):
                undo(record, each)
        except Skip as e:
            skipped.append(agent)
            print(f"skipped {agent}: {e}; not changed (fix it, then unlink again)")
    record.tidy()
    baks = [rel.as_posix() + ".bak" for rels in FILES.values() for rel in rels if (project / backupPath(rel)).is_file()]
    if baks:
        print(f"kept backups of your files: {', '.join(baks)} (delete them when not needed)")
    if skipped:
        print(f"not fully unlinked {project}: .git/info/exclude and the links list stay until then")
        return False
    if mine:
        removeExclude(project)
        saveLinks(lambda links: links.pop(str(project), None))
    print(f"unlinked {project}")
    return True


def isGone(info: dict) -> bool:
    """The brain of this link is not where it was (moved or deleted), on a disk that is there."""
    brain = Path(info["brain"])
    return not paths.isBrain(brain) and Path(brain.anchor or ".").exists()


def holds(project: Path, brain: Path) -> bool:
    """Some hook file of the project runs this brain (also when links.json gives the project to another one)."""
    for agent, rels in FILES.items():
        try:
            data, _ = loadJson(project, rels[0])
            checkFile(data, agent)
            if any(True for _ in ourHandlers(data, agent, brain)):
                return True
        except (OSError, Skip):
            continue
    return False


def projectsOf(brain: Path) -> list[str]:
    """Projects in links.json that are this brain's, still run its hooks (linked to another brain later, before 0.26.0) or name
    a brain that is gone (this one, before it was moved)."""
    return [p for p, info in loadLinks().items() if samePath(info["brain"], brain) or isGone(info) or holds(Path(p), brain)]


def projectFolder(brain: Path, name: str) -> Path | None:
    """brain/projects/<name> (case ignored), or None."""
    return folderOf(brain / "projects", name)


def folderOf(root: Path, name: str) -> Path | None:
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        if folder.is_dir() and folder.name.lower() == name.strip().lower():
            return folder
    return None


def putAway(brain: Path, name: str) -> str | None:
    """Where the notes of a linked project went, "archive/<p>" or "trash/<time>/projects/<p>", when it was put away (often on
    another computer, sync brought it); None while projects/<p>/ holds a file, or when there is no such project at all."""
    def files(folder: Path) -> list[str]:
        return [p.name.lower() for p in fsUtil.walkFiles(folder)]
    if (here := projectFolder(brain, name)) and files(here):
        return None
    if (old := folderOf(brain / "archive", name)) and files(old):
        return old.relative_to(brain).as_posix()
    for day in sorted((brain / "trash").glob("*/projects"), reverse=True):  # with its main note: not one note of it
        if not day.parent.name.endswith(("-undo", "-replaced")) and (old := folderOf(day, name)) and f"{old.name.lower()}.md" in files(old):
            return old.relative_to(brain).as_posix()
    return None


def named(brain: Path, name: str) -> list[Path]:
    """The folders linked to this brain under this project name (`brain unlink shop`)."""
    return [Path(p) for p, i in linksOf(brain).items() if str(i.get("name")).lower() == name.strip().lower()]


def moveProject(brain: Path, name: str, where: str) -> bool:
    """`brain unlink --trash|--archive`: projects/<name>/ -> trash/<YYYY-MM-DD-HHmm>/projects/<name>/ or archive/<name>/.
    Never over an existing folder; nothing is deleted (K17). True if moved."""
    src = projectFolder(brain, name)
    if src is None:
        print(f"no projects/{name}/ in the brain: nothing moved")
        return False
    if where == "trash":
        stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
        dst, n = brain / "trash" / stamp / "projects" / src.name, 2
        while dst.exists():
            dst, n = brain / "trash" / f"{stamp}-{n}" / "projects" / src.name, n + 1
    else:
        dst = brain / "archive" / src.name
        if dst.exists():
            print(f"error: archive/{src.name} exists already; nothing moved (rename one of them)")
            return False
    fsUtil.check(dst, brain)
    from trash import trash  # noqa: PLC0415
    try:
        trash.carry(src, dst)  # whole or not at all
    except trash.TrashError as e:
        print(f"error: projects/{src.name}/ was not moved: a note in it is open in another program. Close it, then run "
              f"`brain unlink {src.name} --{where}`" if e.code == "busy" else f"error: {e}")
        return False
    if where == "archive":
        from links import auto  # noqa: PLC0415
        auto.folderMoved(brain, f"projects/{src.name}", f"archive/{src.name}")
    print(f"moved projects/{src.name}/ -> {dst.relative_to(brain).as_posix()}/")
    return True


def listLinks(brain: Path | None = None) -> None:
    links = linksOf(brain) if brain else loadLinks()
    if not links:
        print("no links")
    for project, info in links.items():
        present = [a for a in agents.AGENTS if (Path(project) / FILES[a][0]).is_file()]
        state = "" if present else "  [missing settings]"
        if away := putAway(Path(info["brain"]), linkName(project, info)):
            state += f"  [put away: {away}/]"
        print(f"{project}  name={info.get('name', '?')}  agents={','.join(info.get('agents', ['claude']))}"
              f"  linked={info.get('linked', '?')}{state}")
