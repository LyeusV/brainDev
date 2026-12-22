"""brain link / unlink / links: use the brain from other project folders.

Per agent, link writes only (paths in the project):
- claude:      .claude/settings.local.json  SessionStart, UserPromptSubmit, Stop, SessionEnd, PreToolUse (secret check) hooks, brain in
                                            additionalDirectories
- codex:       .codex/hooks.json            SessionStart, UserPromptSubmit, Stop, SessionEnd hooks
               .codex/config.toml           marked block: brain in sandbox_workspace_write.writable_roots
- antigravity: .agents/hooks.json           SessionStart + Stop hooks under the "brain" key
plus .git/info/exclude (marked lines) for those files when the project is a git repo,
and %LOCALAPPDATA%/brain/links.json (list of links, disposable, see K6).
A file tracked by git is a team file: that agent is skipped and nothing is changed for it.
unlink removes exactly what link added, and empty files and folders it leaves.
Files are the user's: their CRLF line ends and BOM are kept (fsUtil keepNewlines); a symlinked file is refused.
Guards (link, unlink, doctor --fix through rewriteHooks):
- a JSON file that does not parse, is not an object or has an unexpected hooks layout is never changed: that
  agent is skipped with a message (Skip).
- only our entries change: handlers whose command runs a script in <brain>/.brain/ (path compared without case
  and slash differences), the brain in additionalDirectories, the "brain" key (Antigravity; refused if it holds
  another brain's hooks), the marked TOML block. User entries keep their order; ours stay where they were.
- no change, no write: a file is rewritten only if its content changes (then with its own indent).
- backup: before a file that holds user entries changes, it is copied to <file>.bak next to it (one per file,
  overwritten each time; added to .git/info/exclude with the file). Files holding only our entries get none.
- link refuses the root of a drive, the home folder, the brain, a folder inside it and a folder holding it.
doctor --fix (rewriteHooks) only rewrites the command of our handlers that are still there: it never adds back
what the user removed (a hook, the brain in additionalDirectories, the config.toml block). The one addition:
a hook event that link began writing after the link was made (HOOK_SET, addNewHooks), once.
"""

import copy
import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import host
from clients import agents
from core import lock, fsUtil, paths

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
HOOK_SET = 3
NEW_EVENTS = {2: {"claude": ["UserPromptSubmit"], "codex": ["UserPromptSubmit"]},
              3: {"claude": ["SessionEnd"], "codex": ["SessionEnd"]}}  # brain sync push at session end


def hookCommands(brain: Path, name: str) -> dict:
    """Claude hook commands for a linked project."""
    runtime, py = (brain / ".brain").as_posix(), host.PYTHON
    return {
        "SessionStart": f'{py} -I "{runtime}/hooks/sessionStart.py" --project "{name}"',
        "UserPromptSubmit": f'{py} -I "{runtime}/hooks/userPrompt.py"',
        "Stop": f'{py} -I "{runtime}/hooks/stop.py"',
        "SessionEnd": f'{py} -I "{runtime}/hooks/sessionEnd.py"',
        "PreToolUse": f'{py} -I "{runtime}/hooks/preToolUse.py"',
    }


MATCHERS = {"PreToolUse": "Write|Edit|MultiEdit"}  # Claude: run the secret check only on edits


class Skip(Exception):
    """A file of this agent cannot be changed safely; nothing is written for the agent."""


def isOurs(command, brain: Path) -> bool:
    """The command runs a script of this brain's runtime (case and slash differences ignored)."""
    if not isinstance(command, str):
        return False
    return os.path.normcase(f"{(brain / '.brain').as_posix()}/") in os.path.normcase(command.replace("\\", "/"))


def ourHandler(h, brain: Path) -> bool:
    return isinstance(h, dict) and isOurs(h.get("command"), brain)


def samePath(a, b: Path) -> bool:
    return isinstance(a, str) and bool(a) and os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


# ---- json helpers ----

def readJson(path: Path) -> dict:
    """Our own files (links.json) and doctor reads; raises ValueError for broken JSON."""
    if not path.is_file():
        return {}
    text = fsUtil.readText(path).strip()
    return json.loads(text) if text else {}


def writeJson(path: Path, data: dict, indent="  ") -> None:
    fsUtil.atomicWrite(path, json.dumps(data, indent=indent, ensure_ascii=False) + "\n", keepNewlines=True)


def loadJson(project: Path, rel: Path) -> tuple[dict, str]:
    """(data, text) of a project file; Skip if it is not a JSON object we can change safely."""
    path = project / rel
    if not path.is_file():
        return {}, ""
    try:
        text = fsUtil.readText(path)
    except UnicodeDecodeError:
        raise Skip(f"{rel.as_posix()} is not UTF-8 text") from None
    if not text.strip():
        return {}, text
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        raise Skip(f"{rel.as_posix()} is not valid JSON") from None
    if not isinstance(data, dict):
        raise Skip(f"{rel.as_posix()} is not a JSON object")
    return data, text


def checkHooks(hooks, rel: Path) -> None:
    """Claude/Codex layout: {event: [{matcher?, hooks: [handler]}]}; anything else is not ours to touch."""
    if hooks is None:
        return
    if not isinstance(hooks, dict) or not all(
            isinstance(groups, list) and all(isinstance(g, dict) and isinstance(g.get("hooks", []), list)
                                             for g in groups) for groups in hooks.values()):
        raise Skip(f'{rel.as_posix()} has an unexpected "hooks" layout')


def indentOf(text: str) -> str:
    m = re.search(r"^([ \t]+)\S", text, re.M)
    return m.group(1) if m else "  "


def backupPath(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def backup(path: Path) -> None:
    """One .bak per file, next to it, overwritten each time."""
    fsUtil.copyFile(path, backupPath(path))


def editJson(project: Path, rel: Path, change, strip) -> None:
    """Apply change(data) -> data to a project JSON file. No change, no write. Before changing a file that holds
    user entries (strip(data) -> data without ours is not empty), back it up. Empty result: the file goes."""
    path = project / rel
    data, text = loadJson(project, rel)
    before = copy.deepcopy(data)
    after = change(data)
    if after == before:
        return
    if path.exists() and strip(copy.deepcopy(before)):
        backup(path)
    if after:
        writeJson(path, after, indentOf(text))
    elif path.exists():
        path.unlink()
        removeEmptyDir(path.parent)


def removeEmptyDir(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError:
        pass  # not empty or missing


def placeOurs(hooks: dict, brain: Path, new: dict) -> None:
    """Claude/Codex layout. Drop our handlers (and groups left empty by that) and put the new groups
    (event -> [group]) where our first handler of that event was, else at the end. User entries keep their order."""
    for event in list(hooks):
        groups, at = [], None
        for group in hooks[event]:
            handlers = group.get("hooks", [])
            kept = [h for h in handlers if not ourHandler(h, brain)]
            if len(kept) == len(handlers):
                groups.append(group)
                continue
            if at is None:
                at = len(groups)
            if kept:
                groups.append({**group, "hooks": kept})
        if event in new:
            pos = len(groups) if at is None else at
            groups[pos:pos] = new[event]
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]
    for event, groups in new.items():
        if event not in hooks:
            hooks[event] = groups


def removeOurEvents(hooks: dict, brain: Path) -> None:
    placeOurs(hooks, brain, {})


# ---- claude ----

def checkClaude(settings: dict, rel: Path = SETTINGS) -> None:
    checkHooks(settings.get("hooks"), rel)
    perms = settings.get("permissions", {})
    if not isinstance(perms, dict) or not isinstance(perms.get("additionalDirectories", []), list):
        raise Skip(f'{rel.as_posix()} has an unexpected "permissions" layout')


def removeOurs(settings: dict, brain: Path) -> dict:
    """Remove our hooks and directory from a Claude settings dict; drop containers left empty by that (one that
    was empty already is the user's)."""
    if settings.get("hooks"):
        removeOurEvents(settings["hooks"], brain)
        if not settings["hooks"]:
            del settings["hooks"]
    perms = settings.get("permissions")
    if isinstance(perms, dict) and perms.get("additionalDirectories"):
        perms["additionalDirectories"] = [d for d in perms["additionalDirectories"] if not samePath(d, brain)]
        if not perms["additionalDirectories"]:
            del perms["additionalDirectories"]
        if not perms:
            del settings["permissions"]
    return settings


def claudeGroups(brain: Path, name: str) -> dict:
    return {e: [{**({"matcher": MATCHERS[e]} if e in MATCHERS else {}), "hooks": [{"type": "command", "command": c}]}]
            for e, c in hookCommands(brain, name).items()}


def addOurs(settings: dict, brain: Path, name: str) -> dict:
    placeOurs(settings.setdefault("hooks", {}), brain, claudeGroups(brain, name))
    dirs = settings.setdefault("permissions", {}).setdefault("additionalDirectories", [])
    if not any(samePath(d, brain) for d in dirs):
        dirs.append(brain.as_posix())
    return settings


def linkClaude(project: Path, brain: Path, name: str) -> None:
    def change(data):
        checkClaude(data)
        return addOurs(data, brain, name)
    editJson(project, SETTINGS, change, lambda d: removeOurs(d, brain))


def unlinkClaude(project: Path, brain: Path) -> None:
    def change(data):
        checkClaude(data)
        return removeOurs(data, brain)
    editJson(project, SETTINGS, change, lambda d: removeOurs(d, brain))


# ---- codex ----

def tomlBlock(brain: Path) -> str:
    return (f'{TOML_START}\n[sandbox_workspace_write]\nwritable_roots = ["{brain.as_posix()}"]\n'
            f"{TOML_END}\n")


def withoutTomlBlock(text: str) -> str:
    out, skip = [], False
    for line in text.splitlines(keepends=True):
        if line.strip() == TOML_START:
            skip = True
        elif skip and line.strip() == TOML_END:
            skip = False
        elif not skip:
            out.append(line)
    return "".join(out)


def codexStrip(data: dict, brain: Path) -> dict:
    if isinstance(data.get("hooks"), dict) and data["hooks"]:
        removeOurEvents(data["hooks"], brain)
        if not data["hooks"]:
            del data["hooks"]
    return data


def writeToml(config: Path, old: str, new: str) -> None:
    """Change config.toml only if its text changes; back it up first if it holds user lines."""
    if new == old:
        return
    if old and withoutTomlBlock(old).strip():
        backup(config)
    if new.strip():
        fsUtil.atomicWrite(config, new, keepNewlines=True)
    elif config.exists():
        config.unlink()
        removeEmptyDir(config.parent)


def linkCodex(project: Path, brain: Path, name: str) -> str | None:
    def change(data):
        checkHooks(data.get("hooks"), CODEX_HOOKS)
        placeOurs(data.setdefault("hooks", {}), brain, agents.codexHooks(brain, name))
        return data
    editJson(project, CODEX_HOOKS, change, lambda d: codexStrip(d, brain))  # Skip here: config.toml not touched
    config = project / CODEX_CONFIG
    old = fsUtil.readText(config) if config.exists() else ""
    text = withoutTomlBlock(old)
    if SANDBOX_TABLE.search(text):
        return (f"note: {CODEX_CONFIG.as_posix()} already has [sandbox_workspace_write]; add "
                f'"{brain.as_posix()}" to its writable_roots yourself so Codex can save to the brain')
    if tomlBlock(brain) in old.replace("\r\n", "\n"):
        return None  # block already there: no rewrite
    if text and not text.endswith("\n"):
        text += "\n"
    writeToml(config, old, text + ("\n" if text else "") + tomlBlock(brain))
    return None


def unlinkCodex(project: Path, brain: Path) -> None:
    def change(data):
        checkHooks(data.get("hooks"), CODEX_HOOKS)
        return codexStrip(data, brain)
    editJson(project, CODEX_HOOKS, change, lambda d: codexStrip(d, brain))
    config = project / CODEX_CONFIG
    if config.is_file():
        old = fsUtil.readText(config)
        if TOML_START in old:
            text = withoutTomlBlock(old).rstrip("\n")
            writeToml(config, old, text + "\n" if text.strip() else "")


# ---- antigravity ----

def agyStrip(data: dict, brain: Path) -> dict:
    entry = data.get(agents.AGY_KEY)
    if isinstance(entry, dict) and any(ourHandler(h, brain) for hs in entry.values() if isinstance(hs, list)
                                       for h in hs):
        del data[agents.AGY_KEY]
    return data


def checkAgy(data: dict, brain: Path) -> None:
    entry = data.get(agents.AGY_KEY)
    if entry is None or entry == {}:
        return
    if not isinstance(entry, dict) or not all(isinstance(hs, list) for hs in entry.values()):
        raise Skip(f'{AGY_HOOKS.as_posix()} has an unexpected "{agents.AGY_KEY}" entry')
    if not any(ourHandler(h, brain) for hs in entry.values() for h in hs):
        raise Skip(f'{AGY_HOOKS.as_posix()}: its "{agents.AGY_KEY}" entry is not this brain\'s')


def linkAgy(project: Path, brain: Path, name: str) -> None:
    def change(data):
        checkAgy(data, brain)
        data[agents.AGY_KEY] = agents.agyHooks(brain, name)
        return data
    editJson(project, AGY_HOOKS, change, lambda d: agyStrip(d, brain))


def unlinkAgy(project: Path, brain: Path) -> None:
    editJson(project, AGY_HOOKS, lambda d: agyStrip(d, brain), lambda d: agyStrip(d, brain))


# ---- git ----

def git(project: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True).returncode


def gitPlace(project: Path) -> tuple[Path, str] | None:
    """(the repo's info/exclude, project's path in the repo: "" or "sub/folder/"); None outside a git repo. The project may
    be a subfolder of a repo or a worktree (its .git is a file)."""
    r = subprocess.run(["git", "-C", str(project), "rev-parse", "--is-inside-work-tree", "--git-path", "info/exclude", "--show-prefix"],
                       capture_output=True, text=True, encoding="utf-8")
    lines = r.stdout.split("\n")
    if r.returncode or lines[0] != "true":
        return None
    return Path(os.path.normpath(project / lines[1])), lines[2]


def gitTracked(project: Path, rel: Path) -> bool:
    return git(project, "ls-files", "--error-unmatch", "--", rel.as_posix()) == 0


def gitIgnored(project: Path, rel: Path = SETTINGS) -> bool:
    return git(project, "check-ignore", "-q", "--", rel.as_posix()) == 0


def addExclude(project: Path, rel: Path = SETTINGS) -> bool:
    if not (place := gitPlace(project)) or gitIgnored(project, rel):
        return False
    exclude, prefix = place
    text = fsUtil.readText(exclude) if exclude.exists() else ""
    if text and not text.endswith("\n"):
        text += "\n"
    fsUtil.atomicWrite(exclude, f"{text}{EXCLUDE_MARK}\n{excludeLine(prefix, rel)}\n", keepNewlines=True)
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
    lines, out, n = fsUtil.readText(exclude).splitlines(keepends=True), [], 0
    while n < len(lines):
        if lines[n].strip() == EXCLUDE_MARK and "".join(lines[n + 1:n + 2]).strip() in ours:
            n += 2
        else:
            out.append(lines[n])
            n += 1
    fsUtil.atomicWrite(exclude, "".join(out), keepNewlines=True)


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


# ---- stale hook paths (doctor) ----


def staleFound(project: Path, brain: Path) -> list[tuple[str, str]]:
    """(agent, script) pairs: brain scripts the project's hook files run that are gone (a script that was moved or
    removed in an update). Script relative to .brain/."""
    runtime = f"{(brain / '.brain').as_posix()}/"
    out = []
    for rel in (SETTINGS, CODEX_HOOKS, AGY_HOOKS):
        try:
            data, _ = loadJson(project, rel)
        except (OSError, Skip):
            continue
        events = data.get(agents.AGY_KEY, {}) if rel == AGY_HOOKS else data.get("hooks", {})
        for groups in events.values() if isinstance(events, dict) else []:
            for group in groups if isinstance(groups, list) else []:
                handlers = [group] if rel == AGY_HOOKS else group.get("hooks", []) if isinstance(group, dict) else []
                for h in handlers if isinstance(handlers, list) else []:
                    cmd = h.get("command") if isinstance(h, dict) else None
                    cmd = cmd.replace("\\", "/") if isinstance(cmd, str) else ""
                    at = cmd.lower().find(runtime.lower())  # isOurs ignores case too
                    script = re.split(r'["\s]', cmd[at + len(runtime):], 1)[0] if at >= 0 else ""
                    if script and not (brain / ".brain" / script).is_file():
                        pair = (next(a for a, files in FILES.items() if rel in files), script)
                        if pair not in out:
                            out.append(pair)
    return out


def staleHooks(project: Path, brain: Path) -> list[str]:
    """Scripts (relative to .brain/) the project's hooks run that are gone."""
    return list(dict.fromkeys(script for _, script in staleFound(project, brain)))


def currentCommands(brain: Path, name: str, agent: str) -> dict:
    """{event: command} that link writes today for an agent."""
    if agent == "claude":
        return hookCommands(brain, name)
    if agent == "codex":
        return {e: g[0]["hooks"][0]["command"] for e, g in agents.codexHooks(brain, name).items()}
    return {e: hs[0]["command"] for e, hs in agents.agyHooks(brain, name).items()}


def ourHandlers(data: dict, agent: str, brain: Path):
    """(event, handler) of our handlers in a checked hook file."""
    events = data.get(agents.AGY_KEY if agent == "antigravity" else "hooks") or {}
    for event, groups in events.items():
        for group in groups:
            for h in [group] if agent == "antigravity" else group.get("hooks", []):
                if ourHandler(h, brain):
                    yield event, h


def fixCommands(data: dict, brain: Path, name: str, agent: str) -> bool:
    """Replace the command of our handlers that differ from today's (old script path, no -I) in place.
    Handlers of events link does not write are left alone. True if anything changed."""
    want, changed = currentCommands(brain, name, agent), False
    for event, h in ourHandlers(data, agent, brain):
        new = want.get(event)
        for key in ("command", "commandWindows"):
            if new and key in h and isOurs(h[key], brain) and h[key] != new:
                h[key], changed = new, True
    return changed


def checkFile(data: dict, agent: str, brain: Path) -> None:
    if agent == "claude":
        checkClaude(data)
    elif agent == "codex":
        checkHooks(data.get("hooks"), CODEX_HOOKS)
    else:
        checkAgy(data, brain)


STRIP = {"claude": removeOurs, "codex": codexStrip, "antigravity": agyStrip}


def excludeFiles(project: Path, agent: str) -> list[str]:
    """Add the agent's files (and their .bak) that exist to .git/info/exclude; returns what was added."""
    added = []
    for rel in FILES[agent]:
        for each in (rel, backupPath(rel)):
            if (project / each).exists() and addExclude(project, each):
                added.append(each.as_posix())
    return added


def rewriteHooks(project: Path, brain: Path, name: str, agentList: list[str], dry: bool = False) -> list[str]:
    """doctor --fix: rewrite only the commands of our existing handlers (fixCommands), with link's guards (git
    tracked file, Skip) and backup; never adds a hook, directory or block back. Returns the agents whose hook file
    changed (dry: would change)."""
    done = []
    for agent in agentList:
        if agent not in FILES or any(gitTracked(project, rel) for rel in FILES[agent]):
            continue
        rel = FILES[agent][0]
        try:
            data, _ = loadJson(project, rel)
            checkFile(data, agent, brain)
        except (OSError, Skip):
            continue
        if not fixCommands(data, brain, name, agent):
            continue
        if not dry:
            def change(d, agent=agent):
                checkFile(d, agent, brain)
                fixCommands(d, brain, name, agent)
                return d
            try:
                editJson(project, rel, change, lambda d, agent=agent: STRIP[agent](d, brain))
            except Skip:
                continue
            excludeFiles(project, agent)
        done.append(agent)
    return done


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
    groups = claudeGroups(brain, name) if agent == "claude" else agents.codexHooks(brain, name)
    hooks, changed = data.setdefault("hooks", {}), False
    for event in events:
        if event in groups and not any(ourHandler(h, brain) for g in hooks.get(event, []) for h in g.get("hooks", [])):
            hooks.setdefault(event, []).extend(copy.deepcopy(groups[event]))
            changed = True
    return changed


def addNewHooks(project: Path, brain: Path, name: str, pending: dict, dry: bool = False) -> tuple[list[str], list[str]]:
    """doctor --fix for links older than HOOK_SET: add the new events (pending: agent -> events) with link's guards
    and backup. Returns (agents changed or, dry, that would change; agents that cannot be changed safely)."""
    done, blocked = [], []
    for agent, events in pending.items():
        if agent not in FILES:
            continue
        if any(gitTracked(project, rel) for rel in FILES[agent]):
            blocked.append(agent)
            continue
        rel = FILES[agent][0]
        try:
            data, _ = loadJson(project, rel)
            checkFile(data, agent, brain)
        except (OSError, Skip):
            blocked.append(agent)
            continue
        if not addEvents(data, brain, name, agent, events):
            continue
        if not dry:
            def change(d, agent=agent, events=events):
                checkFile(d, agent, brain)
                addEvents(d, brain, name, agent, events)
                return d
            try:
                editJson(project, rel, change, lambda d, agent=agent: STRIP[agent](d, brain))
            except Skip:
                blocked.append(agent)
                continue
            excludeFiles(project, agent)
        done.append(agent)
    return done, blocked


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


def linkAgent(project: Path, brain: Path, name: str, agent: str) -> str | None:
    """Link one agent; returns a note for the user. Raises Skip before writing anything if a file is not safe."""
    if agent == "claude":
        linkClaude(project, brain, name)
    elif agent == "codex":
        return linkCodex(project, brain, name)
    else:
        linkAgy(project, brain, name)
    return None


def link(project: Path, brain: Path, name: str | None, agentList: list[str] | None = None) -> None:
    name = name or project.name
    done = []
    for agent in agentList or agents.AGENTS:
        tracked = [rel for rel in FILES[agent] if gitTracked(project, rel)]
        if tracked:
            print(f"skipped {agent}: {', '.join(r.as_posix() for r in tracked)} is tracked by git "
                  "(a team file); not changed")
            continue
        try:
            note = linkAgent(project, brain, name, agent)
        except Skip as e:
            print(f"skipped {agent}: {e}; not changed (fix or remove it, then link again)")
            continue
        for each in excludeFiles(project, agent):
            print(f"added {each} to .git/info/exclude")
        if note:
            print(note)
        done.append(agent)
    if not done:
        print("nothing linked")
        return
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    saveLinks(lambda links: links.update(
        {str(project): {"brain": str(brain), "name": name, "agents": done, "linked": stamp, "hookSet": HOOK_SET}}))
    print(f"linked {project} -> {brain} (project name: {name}; agents: {', '.join(done)})")
    print("open a new session in the project. Codex: trust the hooks once with /hooks.")


def unlink(project: Path, brain: Path) -> bool:
    """False: something of the brain is still in the project's files."""
    skipped = []
    for agent, undo in (("claude", unlinkClaude), ("codex", unlinkCodex), ("antigravity", unlinkAgy)):
        try:
            undo(project, brain)
        except Skip as e:
            skipped.append(agent)
            print(f"skipped {agent}: {e}; not changed (fix it, then unlink again)")
    baks = [rel.as_posix() + ".bak" for rels in FILES.values() for rel in rels if (project / backupPath(rel)).is_file()]
    if baks:
        print(f"kept backups of your files: {', '.join(baks)} (delete them when not needed)")
    if skipped:
        print(f"not fully unlinked {project}: .git/info/exclude and the links list stay until then")
        return False
    removeExclude(project)
    saveLinks(lambda links: links.pop(str(project), None))
    print(f"unlinked {project}")
    return True


def projectFolder(brain: Path, name: str) -> Path | None:
    """brain/projects/<name> (case ignored), or None."""
    root = brain / "projects"
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        if folder.is_dir() and folder.name.lower() == name.strip().lower():
            return folder
    return None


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
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    print(f"moved projects/{src.name}/ -> {dst.relative_to(brain).as_posix()}/")
    return True


def listLinks() -> None:
    links = loadLinks()
    if not links:
        print("no links")
    for project, info in links.items():
        present = [a for a in agents.AGENTS if (Path(project) / FILES[a][0]).is_file()]
        state = "" if present else "  [missing settings]"
        print(f"{project}  name={info.get('name', '?')}  agents={','.join(info.get('agents', ['claude']))}"
              f"  linked={info.get('linked', '?')}{state}")
