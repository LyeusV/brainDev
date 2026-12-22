"""Hook config for each agent (Claude Code, Codex, Antigravity), used by deploy and link.

Verified on Windows (2026-12-07): Codex .codex/hooks.json (SessionStart plain stdout, Stop
{"decision":"block"}), Antigravity .agents/hooks.json (SessionStart {"injectSteps": ...},
Stop {"decision":"continue"}; its continuationActive flag stays false, so memory/cardReminder.py keeps its own state).
Antigravity "nothing to say" is `{}` on every path (no reminder, BRAIN_SKIP, crash); not yet checked with agy -p.
UserPromptSubmit (correction hint, memory/corrections.py): Codex only. Both binaries name the event (2026-12-13), but
Antigravity's handler config and input fields are unverified, so it gets none yet (not run with codex exec either).
Neither gives a project dir variable, so commands use absolute paths written at deploy/link time.
SessionEnd (sync push, sync/hooks.py): Claude (seen 2026-12-16 with claude -p) and Codex (the binary names it and clamps
its timeout to 3 s; firing to confirm with the user's hook trust). Antigravity: not registered until verified.
All three files are machine-local (brain sync ignores them): the python command and paths differ per machine
(host.PYTHON); deploy, doctor --fix and `brain setup` write them for this machine.
"""

import json
from pathlib import Path

import host

AGENTS = ["claude", "codex", "antigravity"]
TIMEOUT = 20
AGY_KEY = "brain"  # top-level key in .agents/hooks.json


def command(brain: Path, script: str, agent: str, project: str | None = None) -> str:
    cmd = f'{host.PYTHON} -I "{(brain / ".brain" / script).as_posix()}" --agent {agent}'
    return cmd + (f' --project "{project}"' if project else "")


def codexHandler(cmd: str, context: bool = False) -> dict:
    h = {"type": "command", "command": cmd, "commandWindows": cmd, "timeout": TIMEOUT}
    if context:
        h["additionalContextLimit"] = 4000  # tokens; our context is ~2000
    return h


def codexHooks(brain: Path, project: str | None = None) -> dict:
    """Value of the "hooks" key in .codex/hooks.json."""
    return {
        "SessionStart": [{"hooks": [codexHandler(command(brain, "hooks/sessionStart.py", "codex", project), True)]}],
        "UserPromptSubmit": [{"hooks": [codexHandler(command(brain, "hooks/userPrompt.py", "codex"), True)]}],
        "Stop": [{"hooks": [codexHandler(command(brain, "hooks/stop.py", "codex"))]}],
        "SessionEnd": [{"hooks": [codexHandler(command(brain, "hooks/sessionEnd.py", "codex"))]}],
    }


def agyHooks(brain: Path, project: str | None = None) -> dict:
    """Value of the AGY_KEY entry in .agents/hooks.json."""
    def h(cmd: str) -> dict:
        return {"type": "command", "command": cmd, "timeout": TIMEOUT}
    return {
        "SessionStart": [h(command(brain, "hooks/sessionStart.py", "antigravity", project))],
        "Stop": [h(command(brain, "hooks/stop.py", "antigravity"))],
    }


def claudeSettings() -> dict:
    """The brain's .claude/settings.json: hooks through $CLAUDE_PROJECT_DIR (no absolute path), python per OS."""
    def group(script: str, matcher: str | None = None) -> list:
        g = {"hooks": [{"type": "command", "command": f'{host.PYTHON} -I "$CLAUDE_PROJECT_DIR/.brain/hooks/{script}"'}]}
        return [{"matcher": matcher, **g} if matcher else g]
    return {"hooks": {"SessionStart": group("sessionStart.py"), "UserPromptSubmit": group("userPrompt.py"),
                      "Stop": group("stop.py"), "SessionEnd": group("sessionEnd.py"),
                      "PreToolUse": group("preToolUse.py", "Write|Edit|MultiEdit|NotebookEdit|Bash|PowerShell")}}


def brainFiles(brain: Path) -> dict[str, str]:
    """Generated (machine-local) hook files inside the brain (path relative to the brain: content)."""
    dump = lambda d: json.dumps(d, indent=2) + "\n"  # noqa: E731
    return {
        ".claude/settings.json": dump(claudeSettings()),
        ".codex/hooks.json": dump({"hooks": codexHooks(brain)}),
        ".agents/hooks.json": dump({AGY_KEY: agyHooks(brain)}),
    }
