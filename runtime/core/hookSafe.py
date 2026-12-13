"""Run a hook so it never breaks the agent's turn.

  hookSafe.run("sessionStart", "context.build")   imports the module and calls its main()

- Any crash (also a failed import) fails open: exit 0 with the empty answer of the client
  (nothing; `{}` for Antigravity, which expects JSON). The error class, hook name and time
  (no note text, no path) go to HOOK_ERRORS (last KEEP_ERRORS); brain doctor reports them.
- block=True (PreToolUse secret scan): its deliberate exit 2 still blocks the write.
- BRAIN_SKIP=1 (internal: nested `claude -p` runs, tests): the hook does nothing.
- BRAIN_HOOK_RAISE=1 (internal: deploy --trial, tests): crashes are not hidden.
- stdout and stderr are UTF-8 (Windows consoles default to cp1252/cp857).
"""

import importlib
import json
import os
import sys
from datetime import datetime

from core import fsUtil, paths

HOOK_ERRORS = paths.DATA_DIR / "hookError.json"
KEEP_ERRORS = 10


def enabled(name: str) -> bool:
    return os.environ.get(name, "") not in ("", "0")


def emptyAnswer() -> str:
    """What the client accepts as 'nothing to say'."""
    args = sys.argv[1:]
    agent = args[args.index("--agent") + 1] if "--agent" in args[:-1] else "claude"
    return "{}" if agent == "antigravity" else ""


def record(hook: str, error: BaseException) -> None:
    """Keep the last KEEP_ERRORS hook errors: time, hook, error class. Never raises."""
    try:
        try:
            entries = json.loads(fsUtil.readText(HOOK_ERRORS))
            entries = entries if isinstance(entries, list) else []
        except (OSError, ValueError):
            entries = []
        entries.append({"time": f"{datetime.now():%Y-%m-%d %H:%M}", "hook": hook, "error": type(error).__name__})
        fsUtil.atomicWrite(HOOK_ERRORS, json.dumps(entries[-KEEP_ERRORS:], indent=1) + "\n")
    except Exception:
        pass


def errors() -> list[dict]:
    """Recorded hook errors, oldest first (for doctor)."""
    try:
        data = json.loads(fsUtil.readText(HOOK_ERRORS))
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def run(hook: str, module: str, block: bool = False) -> None:
    """Run module.main() as hook; always exits (0, or 2 for a deliberate block)."""
    if enabled("BRAIN_SKIP"):
        sys.exit(0)
    utf8()
    try:
        importlib.import_module(module).main()
        failed = None
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
        if code != 0 and (block and code == 2 or enabled("BRAIN_HOOK_RAISE")):
            raise
        failed = e if code != 0 else None  # an unexpected exit (argparse error, sys.exit("...")): fail open
    except BaseException as e:
        if enabled("BRAIN_HOOK_RAISE"):
            raise
        failed = e
    if failed is not None:
        record(hook, failed)
        try:
            sys.stdout.write(emptyAnswer())
            sys.stdout.flush()
        except Exception:
            pass
    sys.exit(0)
