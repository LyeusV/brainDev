"""Brain's hooks in an agent's hook file: the command that starts one, finding our handlers, putting them in, taking them out.

The command is one line that every shell reads the same way (cmd, PowerShell, Git Bash, sh: nobody can say which one an
agent uses on a machine), so it is one Python text in double quotes, and what a shell could read as its own ($ % & ' ` !,
letters outside English) is written as \\xNN inside. The hook's file gone (the brain moved, a disk not connected, half an
update): exit 0, nothing happens. `python <missing file>` ends with 2, and 2 blocks the agent's edits and messages.
"""

import ast
import json
import os
import re
from pathlib import Path

import host
from core import fsUtil, jsonEdit

PROJECT_DIR = re.compile(r"\$\{?CLAUDE_PROJECT_DIR\}?|%CLAUDE_PROJECT_DIR%")
# Claude Code names the open project in the environment, for Git Bash as /c/... (Git Bash turns that into C:/... only when the
# path has no letter like ' or &)
FROM_PROJECT = "p=os.environ.get('CLAUDE_PROJECT_DIR','.');p=p[1]+':'+p[2:] if os.name=='nt' and p[:1]+p[2:3]=='//' else p;"
FILE = re.compile(r";f=(p\+)?('(?:[^'\\]|\\.)*');")  # command() writes it
QUOTED = re.compile(r'"([^"]*[/\\]\.brain[/\\][^"]*?\.py)"|(\S*[/\\]\.brain[/\\]\S*?\.py)', re.I)  # until 0.24.1: "<path>.py"
HOOKS = "/.brain/hooks/"


class Skip(Exception):
    """A file of this agent cannot be changed safely; nothing is written for the agent."""


# ---- the command ----

def pyText(text: str) -> str:
    """text as a Python literal without a letter that some shell reads as its own."""
    code = lambda n: f"\\x{n:02x}" if n < 256 else f"\\u{n:04x}" if n < 65536 else f"\\U{n:08x}"  # noqa: E731
    return "'" + re.sub(r"[^A-Za-z0-9 _.,/:()+=@{}-]", lambda m: code(ord(m[0])), text) + "'"


def command(script: str, brain: Path | None = None, args: tuple = (), gone: str = "") -> str:
    """Runs <brain>/.brain/hooks/<script> with args. brain None: the project Claude Code has open is the brain.
    gone: a text to print when the file is not there."""
    where = f"f={pyText(f'{brain.as_posix()}{HOOKS}{script}')};" if brain else f"{FROM_PROJECT}f=p+{pyText(HOOKS + script)};"
    more = f"sys.argv+=[{','.join(pyText(a) for a in args)}];" if args else ""
    return (f'{host.PYTHON} -I -c "import os,runpy,sys;{where}{more}runpy.run_path(f,run_name=\'__main__\') '
            f'if os.path.isfile(f) else {f"print({pyText(gone)})" if gone else None}"')


def script(command, folder: Path | None = None) -> str | None:
    """The .brain script a hook command runs ("C:/x/brain/.brain/hooks/stop.py"), or None. folder: where the hook file is
    (for $CLAUDE_PROJECT_DIR)."""
    if not isinstance(command, str):
        return None
    if m := FILE.search(command):
        try:
            return f"{folder.as_posix() if folder else '$CLAUDE_PROJECT_DIR'}" * bool(m[1]) + ast.literal_eval(m[2])
        except (ValueError, SyntaxError):
            return None
    if folder:
        command = PROJECT_DIR.sub(lambda _: folder.as_posix(), command)
    m = QUOTED.search(command)
    return (m[1] or m[2]).replace("\\", "/") if m else None


def runs(command, brain: Path, folder: Path | None = None) -> bool:
    """The command runs a script of this brain's runtime (case ignored on Windows)."""
    found = script(command, folder)
    return bool(found) and os.path.normcase(found).startswith(os.path.normcase(f"{brain.as_posix()}/.brain/"))


def isHook(command, folder: Path | None = None) -> bool:
    """One of brain's own hooks, of any brain at any place (it may have moved). A handler of the user that runs another
    script of the brain (`brain.py sync`) is not one, as long as that script is there."""
    found = script(command, folder)
    return bool(found) and (HOOKS in found.replace("\\", "/").lower() or not Path(found).is_file())


def brainOf(command) -> Path | None:
    """The brain whose hook this command is."""
    found = script(command)
    return Path(found[:found.lower().rfind("/.brain/")]) if found and isHook(command) else None


# ---- the file ----

def load(path: Path, name: str) -> tuple[dict, str]:
    """(data, text) of a hook file, its text as it is (line ends, BOM); Skip if it is not a JSON object we can change safely."""
    if not path.is_file():
        return {}, ""
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise Skip(f"{name} is not UTF-8 text") from None
    if not text.lstrip("\ufeff").strip():
        return {}, text
    try:
        data = json.loads(text.lstrip("\ufeff"))
    except (ValueError, RecursionError):
        raise Skip(f"{name} is not valid JSON") from None
    if not isinstance(data, dict):
        raise Skip(f"{name} is not a JSON object")
    return data, text


def patch(text: str, data: dict) -> str:
    """text with the data `data`: only what differs is changed (core/jsonEdit.py)."""
    bom = text[:1] if text.startswith("\ufeff") else ""
    return bom + jsonEdit.patch(text[len(bom):], data)


def checkHooks(hooks, name: str) -> None:
    """Claude/Codex layout: {event: [{matcher?, hooks: [handler]}]}; anything else is not ours to touch."""
    if hooks is None:
        return
    if not isinstance(hooks, dict) or not all(
            isinstance(groups, list) and all(isinstance(g, dict) and isinstance(g.get("hooks", []), list)
                                             for g in groups) for groups in hooks.values()):
        raise Skip(f'{name} has an unexpected "hooks" layout')


def place(hooks: dict, mine, new: dict) -> None:
    """Claude/Codex layout. Drop our handlers (mine(command) is true; and groups left empty by that) and put the new groups
    (event -> [group]) where our first handler of that event was, else at the end. User entries keep their order."""
    for event in list(hooks):
        groups, at = [], None
        for group in hooks[event]:
            handlers = group.get("hooks", [])
            kept = [h for h in handlers if not (isinstance(h, dict) and mine(h.get("command")))]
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
        if groups or at is None:  # an event the user left empty stays
            hooks[event] = groups
        else:
            del hooks[event]
    for event, groups in new.items():
        if event not in hooks:
            hooks[event] = groups
