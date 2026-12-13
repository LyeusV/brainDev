"""Find secrets (passwords, keys, tokens) before they land in notes.

  python .brain/secretScan.py     Claude PreToolUse hook (Write|Edit|MultiEdit): blocks writes into the
                                  brain that contain a secret; reads hook JSON from stdin, exit 2 = block
Also used by doctor (existing notes) and capture (text captures). Never prints the secret itself.
"""

import json
import re
import sys
from pathlib import Path

BRAIN = Path(__file__).resolve().parent.parent
PATTERNS = [
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("AWS key", r"\bAKIA[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("API key (sk-)", r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}"),
    ("Slack token", r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("JWT", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("password or key", r"(?i)\b(?:password|passwd|pwd|şifre|sifre|parola|api[_ -]?key|secret|token)\s*[:=]\s*"
                        r"[\"']?(?=[^\s\"'`]*\d)(?=[^\s\"'`]*[A-Za-z])[^\s\"'`<>]{8,}"),
]
COMPILED = [(name, re.compile(p)) for name, p in PATTERNS]
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}


def scan(text: str) -> list[str]:
    """Kinds of secrets found (no values)."""
    return [name for name, rx in COMPILED if rx.search(text)]


def written(toolInput: dict) -> str:
    parts = [toolInput.get("content", ""), toolInput.get("new_string", "")]
    parts += [e.get("new_string", "") for e in toolInput.get("edits", []) if isinstance(e, dict)]
    return "\n".join(p for p in parts if isinstance(p, str))


def hook(data: dict, brain: Path = BRAIN) -> str | None:
    """Reason to block, or None."""
    if data.get("tool_name") not in EDIT_TOOLS:
        return None
    toolInput = data.get("tool_input") or {}
    path = Path(toolInput.get("file_path", ""))
    if not path.is_absolute():
        path = Path(data.get("cwd") or ".") / path
    path = path.resolve()
    if path != brain and brain not in path.parents:
        return None
    if "private" in path.relative_to(brain).parts[:-1]:  # secrets are allowed in private/ (never read by agents)
        return None
    found = scan(written(toolInput))
    if not found:
        return None
    return (f"brain: blocked, this looks like a secret ({', '.join(found)}). Secrets go only into a new file in private/. "
            "Tell the user; put it there or save a placeholder like <secret in private/> instead.")


if __name__ == "__main__":
    try:
        reason = hook(json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}"))
    except Exception:  # a broken check must not block the agent
        reason = None
    if reason:
        sys.stderr.write(reason + "\n")
        sys.exit(2)
