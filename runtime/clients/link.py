"""brain link / unlink / links: use the brain from other project folders.

Per agent, link writes only (paths in the project):
- claude:      .claude/settings.local.json  SessionStart, Stop, PreToolUse (secret check) hooks, brain in additionalDirectories
- codex:       .codex/hooks.json            SessionStart + Stop hooks
               .codex/config.toml           marked block: brain in sandbox_workspace_write.writable_roots
- antigravity: .agents/hooks.json           SessionStart + Stop hooks under the "brain" key
plus .git/info/exclude (marked lines) for those files when the project is a git repo,
and %LOCALAPPDATA%/brain/links.json (list of links, disposable, see K6).
A file tracked by git is a team file: that agent is skipped and nothing is changed for it.
unlink removes exactly what link added, and empty files and folders it leaves.
Files are the user's: their CRLF line ends and BOM are kept (fsUtil keepNewlines); a symlinked file is refused.
"""

import json
import subprocess
from datetime import datetime
from pathlib import Path

from clients import agents
from core import fsUtil, paths

SETTINGS = Path(".claude") / "settings.local.json"
CODEX_HOOKS = Path(".codex") / "hooks.json"
CODEX_CONFIG = Path(".codex") / "config.toml"
AGY_HOOKS = Path(".agents") / "hooks.json"
FILES = {"claude": [SETTINGS], "codex": [CODEX_HOOKS, CODEX_CONFIG], "antigravity": [AGY_HOOKS]}
EXCLUDE_MARK = "# added by brain link"
TOML_START, TOML_END = "# added by brain link", "# end brain link"
LINKS_FILE = paths.DATA_DIR / "links.json"


def hookCommands(brain: Path, name: str) -> dict:
    """Claude hook commands for a linked project."""
    runtime = (brain / ".brain").as_posix()
    return {
        "SessionStart": f'python -I "{runtime}/hooks/sessionStart.py" --project "{name}"',
        "Stop": f'python -I "{runtime}/hooks/stop.py"',
        "PreToolUse": f'python -I "{runtime}/hooks/preToolUse.py"',
    }


MATCHERS = {"PreToolUse": "Write|Edit|MultiEdit"}  # Claude: run the secret check only on edits


def isOurs(command: str, brain: Path) -> bool:
    return f"{(brain / '.brain').as_posix()}/" in command


# ---- json helpers ----

def readJson(path: Path) -> dict:
    if not path.is_file():
        return {}
    text = fsUtil.readText(path).strip()
    return json.loads(text) if text else {}


def writeJson(path: Path, data: dict) -> None:
    fsUtil.atomicWrite(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n", keepNewlines=True)


def saveOrDelete(path: Path, data: dict) -> None:
    if data:
        writeJson(path, data)
    elif path.exists():
        path.unlink()
        removeEmptyDir(path.parent)


def removeEmptyDir(folder: Path) -> None:
    try:
        folder.rmdir()
    except OSError:
        pass  # not empty or missing


def removeOurEvents(hooks: dict, brain: Path) -> None:
    """Claude/Codex layout: event -> [ {matcher?, hooks: [handler]} ]. Drops our handlers in place."""
    for event in list(hooks):
        groups = []
        for group in hooks[event]:
            kept = [h for h in group.get("hooks", []) if not isOurs(h.get("command", ""), brain)]
            if kept:
                groups.append({**group, "hooks": kept})
        if groups:
            hooks[event] = groups
        else:
            del hooks[event]


def addEvents(hooks: dict, new: dict) -> None:
    for event, groups in new.items():
        hooks.setdefault(event, []).extend(groups)


# ---- claude ----

def removeOurs(settings: dict, brain: Path) -> dict:
    """Remove our hooks and directory from a Claude settings dict; drop containers left empty."""
    hooks = settings.get("hooks", {})
    removeOurEvents(hooks, brain)
    if "hooks" in settings and not hooks:
        del settings["hooks"]
    perms = settings.get("permissions", {})
    dirs = [d for d in perms.get("additionalDirectories", []) if Path(d) != brain]
    if dirs:
        perms["additionalDirectories"] = dirs
    elif "additionalDirectories" in perms:
        del perms["additionalDirectories"]
    if "permissions" in settings and not perms:
        del settings["permissions"]
    return settings


def addOurs(settings: dict, brain: Path, name: str) -> dict:
    hooks = settings.setdefault("hooks", {})
    addEvents(hooks, {e: [{**({"matcher": MATCHERS[e]} if e in MATCHERS else {}),
                           "hooks": [{"type": "command", "command": c}]}]
                      for e, c in hookCommands(brain, name).items()})
    settings.setdefault("permissions", {}).setdefault("additionalDirectories", []).append(brain.as_posix())
    return settings


def linkClaude(project: Path, brain: Path, name: str) -> None:
    path = project / SETTINGS
    writeJson(path, addOurs(removeOurs(readJson(path), brain), brain, name))


def unlinkClaude(project: Path, brain: Path) -> None:
    path = project / SETTINGS
    if path.is_file():
        saveOrDelete(path, removeOurs(readJson(path), brain))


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


def linkCodex(project: Path, brain: Path, name: str) -> str | None:
    path = project / CODEX_HOOKS
    data = readJson(path)
    hooks = data.setdefault("hooks", {})
    removeOurEvents(hooks, brain)
    addEvents(hooks, agents.codexHooks(brain, name))
    writeJson(path, data)
    config = project / CODEX_CONFIG
    text = withoutTomlBlock(fsUtil.readText(config)) if config.exists() else ""
    if "[sandbox_workspace_write]" in text:
        return (f"note: {CODEX_CONFIG.as_posix()} already has [sandbox_workspace_write]; add "
                f'"{brain.as_posix()}" to its writable_roots yourself so Codex can save to the brain')
    if text and not text.endswith("\n"):
        text += "\n"
    fsUtil.atomicWrite(config, text + ("\n" if text else "") + tomlBlock(brain), keepNewlines=True)
    return None


def unlinkCodex(project: Path, brain: Path) -> None:
    path = project / CODEX_HOOKS
    if path.is_file():
        data = readJson(path)
        hooks = data.get("hooks", {})
        removeOurEvents(hooks, brain)
        if not hooks:
            data.pop("hooks", None)
        saveOrDelete(path, data)
    config = project / CODEX_CONFIG
    if config.is_file():
        text = withoutTomlBlock(fsUtil.readText(config)).rstrip("\n")
        if text.strip():
            fsUtil.atomicWrite(config, text + "\n", keepNewlines=True)
        else:
            config.unlink()
            removeEmptyDir(config.parent)


# ---- antigravity ----

def linkAgy(project: Path, brain: Path, name: str) -> None:
    path = project / AGY_HOOKS
    data = readJson(path)
    data[agents.AGY_KEY] = agents.agyHooks(brain, name)
    writeJson(path, data)


def unlinkAgy(project: Path, brain: Path) -> None:
    path = project / AGY_HOOKS
    if path.is_file():
        data = readJson(path)
        entry = data.get(agents.AGY_KEY, {})
        if any(isOurs(h.get("command", ""), brain) for hs in entry.values() for h in hs):
            del data[agents.AGY_KEY]
        saveOrDelete(path, data)


# ---- git ----

def isGitRepo(project: Path) -> bool:
    return (project / ".git").is_dir()


def git(project: Path, *args: str) -> int:
    return subprocess.run(["git", "-C", str(project), *args], capture_output=True).returncode


def gitTracked(project: Path, rel: Path) -> bool:
    return isGitRepo(project) and git(project, "ls-files", "--error-unmatch", "--", rel.as_posix()) == 0


def gitIgnored(project: Path, rel: Path = SETTINGS) -> bool:
    return git(project, "check-ignore", "-q", "--", rel.as_posix()) == 0


def addExclude(project: Path, rel: Path = SETTINGS) -> bool:
    if not isGitRepo(project) or gitIgnored(project, rel):
        return False
    exclude = project / ".git" / "info" / "exclude"
    text = fsUtil.readText(exclude) if exclude.exists() else ""
    if text and not text.endswith("\n"):
        text += "\n"
    fsUtil.atomicWrite(exclude, f"{text}{EXCLUDE_MARK}\n{rel.as_posix()}\n", keepNewlines=True)
    return True


def removeExclude(project: Path) -> None:
    """Remove every marked line pair added by link."""
    exclude = project / ".git" / "info" / "exclude"
    if not exclude.is_file():
        return
    out, skipNext = [], False
    for line in fsUtil.readText(exclude).splitlines(keepends=True):
        if skipNext:
            skipNext = False
            continue
        if line.strip() == EXCLUDE_MARK:
            skipNext = True
            continue
        out.append(line)
    fsUtil.atomicWrite(exclude, "".join(out), keepNewlines=True)


# ---- links list ----

def saveLinks(update) -> None:
    links = readJson(LINKS_FILE)
    update(links)
    if links:
        writeJson(LINKS_FILE, links)
    elif LINKS_FILE.exists():
        LINKS_FILE.unlink()
        removeEmptyDir(LINKS_FILE.parent)  # folder may hold other data


# ---- old hook paths (doctor) ----

LEGACY_SCRIPTS = {"context.py", "cardReminder.py", "secretScan.py"}  # flat layout; shims keep them working


def staleFound(project: Path, brain: Path) -> list[tuple[str, str]]:
    """(agent, script) pairs: brain scripts the project's hook files run that are gone or only legacy shims
    (e.g. .brain/context.py of the flat layout, before the hooks moved to .brain/hooks/). Script relative to .brain/."""
    runtime = f"{(brain / '.brain').as_posix()}/"
    out = []
    for rel in (SETTINGS, CODEX_HOOKS, AGY_HOOKS):
        try:
            data = readJson(project / rel)
        except (OSError, ValueError):
            continue
        events = data.get(agents.AGY_KEY, {}) if rel == AGY_HOOKS else data.get("hooks", {})
        for groups in events.values() if isinstance(events, dict) else []:
            for group in groups:
                for h in [group] if rel == AGY_HOOKS else group.get("hooks", []):
                    cmd = h.get("command", "")
                    script = cmd.split(runtime, 1)[1].split('"', 1)[0] if isOurs(cmd, brain) else ""
                    if script and (script in LEGACY_SCRIPTS or not (brain / ".brain" / script).is_file()):
                        pair = (next(a for a, files in FILES.items() if rel in files), script)
                        if pair not in out:
                            out.append(pair)
    return out


def staleHooks(project: Path, brain: Path) -> list[str]:
    """Scripts (relative to .brain/) the project's hooks run that are gone or legacy shims."""
    return list(dict.fromkeys(script for _, script in staleFound(project, brain)))


def rewriteHooks(project: Path, brain: Path, name: str, agentList: list[str]) -> list[str]:
    """Write the current hook commands again (what link writes); files tracked by git are skipped.
    Returns the agents it rewrote."""
    done = []
    for agent in agentList:
        if any(gitTracked(project, rel) for rel in FILES.get(agent, [])):
            continue
        done.append(agent)
        if agent == "claude":
            linkClaude(project, brain, name)
        elif agent == "codex":
            linkCodex(project, brain, name)
        elif agent == "antigravity":
            linkAgy(project, brain, name)
    return done


# ---- commands ----

def link(project: Path, brain: Path, name: str | None, agentList: list[str] | None = None) -> None:
    name = name or project.name
    done = []
    for agent in agentList or agents.AGENTS:
        tracked = [rel for rel in FILES[agent] if gitTracked(project, rel)]
        if tracked:
            print(f"skipped {agent}: {', '.join(r.as_posix() for r in tracked)} is tracked by git "
                  "(a team file); not changed")
            continue
        note = None
        if agent == "claude":
            linkClaude(project, brain, name)
        elif agent == "codex":
            note = linkCodex(project, brain, name)
        else:
            linkAgy(project, brain, name)
        for rel in FILES[agent]:
            if (project / rel).exists() and addExclude(project, rel):
                print(f"added {rel.as_posix()} to .git/info/exclude")
        if note:
            print(note)
        done.append(agent)
    if not done:
        print("nothing linked")
        return
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    saveLinks(lambda links: links.update(
        {str(project): {"brain": str(brain), "name": name, "agents": done, "linked": stamp}}))
    print(f"linked {project} -> {brain} (project name: {name}; agents: {', '.join(done)})")
    print("open a new session in the project. Codex: trust the hooks once with /hooks.")


def unlink(project: Path, brain: Path) -> None:
    unlinkClaude(project, brain)
    unlinkCodex(project, brain)
    unlinkAgy(project, brain)
    removeExclude(project)
    saveLinks(lambda links: links.pop(str(project), None))
    print(f"unlinked {project}")


def listLinks() -> None:
    links = readJson(LINKS_FILE)
    if not links:
        print("no links")
    for project, info in links.items():
        present = [a for a in agents.AGENTS if (Path(project) / FILES[a][0]).is_file()]
        state = "" if present else "  [missing settings]"
        print(f"{project}  name={info['name']}  agents={','.join(info.get('agents', ['claude']))}"
              f"  linked={info['linked']}{state}")
