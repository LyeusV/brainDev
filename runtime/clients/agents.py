"""Hook config for each agent (Claude Code, Codex, Antigravity), used by deploy and link.

Verified on Windows (2026-12-07): Codex .codex/hooks.json (SessionStart plain stdout, Stop
{"decision":"block"}), Antigravity .agents/hooks.json (SessionStart {"injectSteps": ...},
Stop {"decision":"continue"}; its continuationActive flag stays false, so memory/cardReminder.py keeps its own state).
Antigravity "nothing to say" is `{}` on every path (no reminder, BRAIN_SKIP, crash); not yet checked with agy -p.
UserPromptSubmit (correction hint, memory/corrections.py): Codex only. Both binaries name the event (2026-12-13), but
Antigravity's handler config and input fields are unverified, so it gets none yet (not run with codex exec either).
Codex and Antigravity give no project dir variable, so their commands hold absolute paths written at deploy/link time.
SessionEnd (sync push, sync/hooks.py): Claude (seen 2026-12-16 with claude -p) and Codex (the binary names it and clamps
its timeout to 3 s; firing to confirm with the user's hook trust). Antigravity: not registered until verified.
The brain's own three files are machine-local (brain sync ignores them): the python command and paths differ per machine
(host.PYTHON); deploy, doctor --fix and `brain setup` write them for this machine. They are the user's too (permissions, own
hooks): only our handlers in them are changed (brainFiles).
"""

import json
from pathlib import Path

from clients import hookFile
from clients.hookFile import Skip
from core import features, fsUtil
from trash import trash

AGENTS = ["claude", "codex", "antigravity"]
TIMEOUT = 20
AGY_KEY = "brain"  # top-level key in .agents/hooks.json
MATCHERS = {"PreToolUse": "Write|Edit|MultiEdit|NotebookEdit"}  # Claude, linked project: keep the old text (brain undo) only on edits
SHELL_TOO = "Write|Edit|MultiEdit|NotebookEdit|Bash|PowerShell"  # in the brain also on shell commands
CLAUDE, CODEX, AGY = ".claude/settings.json", ".codex/hooks.json", ".agents/hooks.json"  # in the brain
# Claude asks the user before it opens a file in private/ (a Read rule covers no shell command); a search through all
# folders skips private/ by the brain's .ignore file. SEARCH: `brain search --private` shows lines of those notes.
SEARCH = "*search*--private*"
ASK = ["Read(/**/private/**)", "Bash(*private/*)", "PowerShell(*private*)", f"Bash({SEARCH})"]
GONE = "brain: its folder cannot be reached now, so nothing about the user is loaded. Tell the user (moved, or a disk not connected?)."


def claudeHooks(brain: Path | None = None, project: str = "", matcher: str = SHELL_TOO, more: dict | None = None) -> dict:
    """The "hooks" value of Claude Code. brain None: the brain's own file, no absolute path in it. more: {event: matcher} of the
    switched-on features (core/features.py)."""
    def group(event: str, script: str, *args) -> list:
        h = {"type": "command", "command": hookFile.command(script, brain, args, GONE if event == "SessionStart" else "")}
        only = matcher if event == "PreToolUse" else (more or {}).get(event)
        return [{**({"matcher": only} if only else {}), "hooks": [h]}]
    return {"SessionStart": group("SessionStart", "sessionStart.py", *(["--project", project] if project else [])),
            "UserPromptSubmit": group("UserPromptSubmit", "userPrompt.py"), "Stop": group("Stop", "stop.py"),
            "SessionEnd": group("SessionEnd", "sessionEnd.py"), "PreToolUse": group("PreToolUse", "preToolUse.py"),
            **{event: group(event, "asks.py") for event in more or {}}}


def withAsk(settings: dict, rules: list[str], ours: list[str]) -> dict:
    """Put `rules` under permissions.ask of Claude's settings, and none of `ours` besides. A rule that the user wrote under
    "allow" is switched off; entries of the user, and a layout we do not know, stay as they are."""
    perms = settings.get("permissions", {})
    if not isinstance(perms, dict) or not all(isinstance(perms.get(k, []), list) for k in ("ask", "allow")):
        return settings
    now, want = perms.get("ask", []), [r for r in rules if r not in perms.get("allow", [])]
    ask = [r for r in now if r in want or r not in ours]
    ask += [r for r in want if r not in ask]
    if ask == now:
        return settings
    settings["permissions"] = {k: v for k, v in {**perms, "ask": ask}.items() if k != "ask" or v}
    if not settings["permissions"]:
        del settings["permissions"]
    return settings


def command(brain: Path, script: str, agent: str, project: str | None = None) -> str:
    gone = "{}" if agent == "antigravity" else GONE if script == "sessionStart.py" else ""
    return hookFile.command(script, brain, ("--agent", agent, *(["--project", project] if project else [])), gone)


def codexHandler(cmd: str, context: bool = False) -> dict:
    h = {"type": "command", "command": cmd, "commandWindows": cmd, "timeout": TIMEOUT}
    if context:
        h["additionalContextLimit"] = 4000  # tokens; our context is ~2000
    return h


def codexHooks(brain: Path, project: str | None = None) -> dict:
    """Value of the "hooks" key in .codex/hooks.json."""
    return {
        "SessionStart": [{"hooks": [codexHandler(command(brain, "sessionStart.py", "codex", project), True)]}],
        "UserPromptSubmit": [{"hooks": [codexHandler(command(brain, "userPrompt.py", "codex"), True)]}],
        "Stop": [{"hooks": [codexHandler(command(brain, "stop.py", "codex"))]}],
        "SessionEnd": [{"hooks": [codexHandler(command(brain, "sessionEnd.py", "codex"))]}],
        **{event: [{"hooks": [codexHandler(command(brain, "asks.py", "codex"))]}] for event in features.hooks(brain, "codex")},
    }


def agyHooks(brain: Path, project: str | None = None) -> dict:
    """Value of the AGY_KEY entry in .agents/hooks.json."""
    def h(cmd: str) -> dict:
        return {"type": "command", "command": cmd, "timeout": TIMEOUT}
    return {
        "SessionStart": [h(command(brain, "sessionStart.py", "antigravity", project))],
        "Stop": [h(command(brain, "stop.py", "antigravity"))],
    }


def fresh(brain: Path) -> dict[str, dict]:
    """The brain's own hook files without anything of the user."""
    return {CLAUDE: withAsk({"hooks": claudeHooks(more=features.hooks(brain, "claude"))}, ASK, ASK), CODEX: {"hooks": codexHooks(brain)}, AGY: {AGY_KEY: agyHooks(brain)}}


def brainFiles(brain: Path) -> dict[str, str]:
    """The brain's own (machine-local) hook files as they must be: path relative to the brain -> text. The user's entries stay
    as they are, letter for letter. A file that cannot be read as one is written anew (unreadable() names them)."""
    out = {}
    for rel, new in fresh(brain).items():
        try:
            data, text = hookFile.load(brain / rel, rel)
            if rel == AGY:
                data = {**data, **new}
            else:
                hookFile.checkHooks(data.get("hooks"), rel)
                data["hooks"] = data.get("hooks") or {}
                hookFile.place(data["hooks"], lambda c: hookFile.isHook(c, brain), new["hooks"])
                if rel == CLAUDE:
                    withAsk(data, ASK, ASK)
        except (Skip, OSError):
            data, text = new, ""
        out[rel] = hookFile.patch(text, data) if text.strip() else json.dumps(data, indent=2) + "\n"
    return out


def asIn(brain: Path, src: Path) -> dict[str, bytes]:
    """The brain's hook files with brain's handlers written as in src (a backup of an older version): that version's doctor knows
    only its own way to write them. The user's entries stay as they are now."""
    out = {}
    for rel in fresh(brain):
        try:
            then, _ = hookFile.load(src / rel, rel)
            data, text = hookFile.load(brain / rel, rel)
            if rel == AGY:
                if not then.get(AGY_KEY):
                    continue
                data = {**data, AGY_KEY: then[AGY_KEY]}
            else:
                for each in (then, data):
                    hookFile.checkHooks(each.get("hooks"), rel)
                ours = {}
                for event, groups in (then.get("hooks") or {}).items():
                    only = [{**g, "hooks": [h for h in g.get("hooks", []) if isinstance(h, dict) and hookFile.isHook(h.get("command"), src)]} for g in groups]
                    if only := [g for g in only if g["hooks"]]:
                        ours[event] = only
                if not ours:
                    continue
                data["hooks"] = data.get("hooks") or {}
                hookFile.place(data["hooks"], lambda c: hookFile.isHook(c, brain), ours)
                if rel == CLAUDE:
                    perms = then.get("permissions")
                    withAsk(data, [r for r in ASK if isinstance(perms, dict) and r in (perms.get("ask") or [])], ASK)
            if text.strip():
                out[rel] = hookFile.patch(text, data).encode("utf-8")
        except (Skip, OSError):
            continue
    return out


def outdated(brain: Path) -> list[str]:
    """Hook files of the brain that are missing or whose brain handlers are not today's."""
    return [rel for rel, text in brainFiles(brain).items()
            if not (brain / rel).is_file() or (brain / rel).read_bytes() != text.encode("utf-8")]


def writeBrainFiles(brain: Path, rels: list[str] | None = None) -> list[str]:
    """Write the brain's hook files that are not as they must be (rels: only these); returns them. One that cannot be read is
    copied to trash/ first."""
    texts, damaged = brainFiles(brain), unreadable(brain)
    done = [rel for rel in outdated(brain) if rels is None or rel in rels]
    for rel in done:
        if rel in damaged:
            fsUtil.copyFile(brain / rel, trash.freePlace(brain, rel), root=brain)
        fsUtil.atomicWrite(brain / rel, texts[rel], root=brain)
    return done


def unreadable(brain: Path) -> list[str]:
    """Hook files of the brain that are there but brainFiles would write anew."""
    out = []
    for rel in fresh(brain):
        try:
            data, _ = hookFile.load(brain / rel, rel)
            hookFile.checkHooks(data.get("hooks") if rel != AGY else None, rel)
        except (Skip, OSError):
            out.append(rel)
    return out
