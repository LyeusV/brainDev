"""brain link / unlink / links: use the brain from other project folders (Claude Code).

link writes only:
- <project>/.claude/settings.local.json: SessionStart + Stop hooks, brain in additionalDirectories
- <project>/.git/info/exclude: one marked line, if the project is a git repo and the file is not ignored yet
- %LOCALAPPDATA%/brain/links.json: list of links (disposable, see K6)
unlink removes exactly these.
"""

import json
import os
import subprocess
from datetime import datetime
from pathlib import Path

SETTINGS = Path(".claude") / "settings.local.json"
EXCLUDE_MARK = "# added by brain link"
LINKS_FILE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "brain" / "links.json"


def hookCommands(brain: Path, name: str) -> dict:
    runtime = (brain / ".brain").as_posix()
    return {
        "SessionStart": f'python "{runtime}/context.py" --project "{name}"',
        "Stop": f'python "{runtime}/cardReminder.py"',
    }


def isOurs(command: str, brain: Path) -> bool:
    return f"{(brain / '.brain').as_posix()}/" in command


def readJson(path: Path) -> dict:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8").strip()
    return json.loads(text) if text else {}


def writeJson(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def removeOurs(settings: dict, brain: Path) -> dict:
    """Remove our hooks and directory from a settings dict; drop containers left empty."""
    hooks = settings.get("hooks", {})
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
    for event, command in hookCommands(brain, name).items():
        hooks.setdefault(event, []).append({"hooks": [{"type": "command", "command": command}]})
    dirs = settings.setdefault("permissions", {}).setdefault("additionalDirectories", [])
    dirs.append(brain.as_posix())
    return settings


def gitIgnored(project: Path) -> bool:
    r = subprocess.run(["git", "-C", str(project), "check-ignore", "-q", SETTINGS.as_posix()],
                       capture_output=True)
    return r.returncode == 0


def excludeFile(project: Path) -> Path | None:
    git = project / ".git"
    return git / "info" / "exclude" if git.is_dir() else None


def addExclude(project: Path) -> bool:
    exclude = excludeFile(project)
    if exclude is None or gitIgnored(project):
        return False
    exclude.parent.mkdir(parents=True, exist_ok=True)
    text = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if text and not text.endswith("\n"):
        text += "\n"
    exclude.write_text(f"{text}{EXCLUDE_MARK}\n{SETTINGS.as_posix()}\n", encoding="utf-8")
    return True


def removeExclude(project: Path) -> None:
    exclude = excludeFile(project)
    if exclude is None or not exclude.is_file():
        return
    lines = exclude.read_text(encoding="utf-8").splitlines(keepends=True)
    out, skip = [], False
    for line in lines:
        if line.strip() == EXCLUDE_MARK:
            skip = True
            continue
        if skip and line.strip() == SETTINGS.as_posix():
            skip = False
            continue
        skip = False
        out.append(line)
    exclude.write_text("".join(out), encoding="utf-8")


def saveLinks(update) -> None:
    links = readJson(LINKS_FILE)
    update(links)
    if links:
        writeJson(LINKS_FILE, links)
    elif LINKS_FILE.exists():
        LINKS_FILE.unlink()
        try:
            LINKS_FILE.parent.rmdir()
        except OSError:
            pass  # folder holds other data


def link(project: Path, brain: Path, name: str | None) -> None:
    name = name or project.name
    path = project / SETTINGS
    settings = addOurs(removeOurs(readJson(path), brain), brain, name)
    writeJson(path, settings)
    print(f"linked {project} -> {brain} (project name: {name})")
    if addExclude(project):
        print(f"added {SETTINGS.as_posix()} to .git/info/exclude")
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    saveLinks(lambda links: links.update({str(project): {"brain": str(brain), "name": name, "linked": stamp}}))
    print("open a new Claude Code session in the project to use it")


def unlink(project: Path, brain: Path) -> None:
    path = project / SETTINGS
    if path.is_file():
        settings = removeOurs(readJson(path), brain)
        if settings:
            writeJson(path, settings)
        else:
            path.unlink()
            try:
                path.parent.rmdir()
            except OSError:
                pass  # .claude/ holds other files
    removeExclude(project)
    saveLinks(lambda links: links.pop(str(project), None))
    print(f"unlinked {project}")


def listLinks() -> None:
    links = readJson(LINKS_FILE)
    if not links:
        print("no links")
    for project, info in links.items():
        state = "" if (Path(project) / SETTINGS).is_file() else "  [missing settings]"
        print(f"{project}  name={info['name']}  linked={info['linked']}{state}")
