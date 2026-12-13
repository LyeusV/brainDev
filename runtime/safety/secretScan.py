"""Find secrets (passwords, keys, tokens) before they land in notes.

  python .brain/hooks/preToolUse.py   Claude PreToolUse hook (Write|Edit|MultiEdit|Bash|PowerShell): blocks writes
                                  into the brain that contain a secret; reads hook JSON from stdin, exit 2 = block
Shell commands: blocked only when the command text holds a secret, looks like a write (WRITE_HINT) and aims at the
brain (run in the brain, or the brain path in the text) and not at private/. A guess from the text: a script that
reads the secret from elsewhere is missed. Linked projects run this hook only for Write/Edit (Bash there is too frequent).
Also used by doctor (existing notes) and capture (text captures). Never prints the secret itself.
Known token formats (prefix list) and `name: value` / `NAME=value` lines (.env, config, JSON) whose name holds
password, passwd, pwd, secret, token, api key, access key, account key, private key (also DB_PASSWORD,
aws_secret_access_key, client_secret ...). Such a value counts only if it looks random: at least 10 characters,
letters and digits, not a path or URL, not a call `f(x)`, not words joined by - _ . (v2-release-notes, gpt4o-mini).
Placeholder values of docs and examples (sk-..., <your-key>, xxxx, ...EXAMPLE, YOUR_TOKEN, ${X}, changeme, one
repeated character) do not count. A real password made only of letters (correcthorsebatterystaple) is missed.
"""

import json
import re
import sys
from pathlib import Path

from core import paths

BRAIN = paths.ROOT
RAND = r"(?=[A-Za-z0-9_-]*\d)"  # a real key mixes in digits: "sk-learn-is-a-library" is no key
SECRET_NAME = (r"(?<![A-Za-z0-9])[A-Za-z0-9_.-]*?(?:password|passwd|pwd|şifre|sifre|parola|secret|token|api[_ -]?key|"
               r"access[_-]?key|account[_-]?key|private[_-]?key)(?:[_-][A-Za-z0-9]+)*")  # DB_PASSWORD, client_secret
VALUE = r"[^\s\"'`<>()]"  # a value ends at a quote, space, bracket: getToken(user1) is a call
PATTERNS = [  # (kind, regex); a group named v is the value the placeholder check looks at (else the whole match)
    ("private key", r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----(?P<v>[^-]{0,60})"),
    ("AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("Anthropic key", r"\bsk-ant-" + RAND + r"[A-Za-z0-9_-]{20,}"),
    ("OpenAI key", r"\bsk-(?!ant-)" + RAND + r"[A-Za-z0-9_-]{20,}"),  # also sk-proj-, sk-svcacct-
    ("Stripe key", r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"),
    ("Slack token", r"\b(?:xox[abposr]|xapp)-[A-Za-z0-9-]{10,}"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}"),
    ("JWT", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("bearer token", r"(?i)\bbearer\s+(?P<v>(?=[A-Za-z0-9._~+/-]*\d)[A-Za-z0-9._~+/-]{20,}=*)"),
    ("password in URL", r"\b[a-z][a-z0-9+.-]*://[^\s:/@]+:(?P<v>[^\s:/@]{3,})@[^\s/]"),
    ("password or key", r"(?i)" + SECRET_NAME + r"[\"']?\s*[:=]\s*[\"']?"
                        r"(?P<v>(?=" + VALUE + r"*\d)(?=" + VALUE + r"*[A-Za-z])" + VALUE + r"{10,})"),
]
COMPILED = [(name, re.compile(p)) for name, p in PATTERNS]
# docs and examples: sk-..., <your-key>, xxxx, AKIAIOSFODNN7EXAMPLE, YOUR_TOKEN, ${TOKEN}, changeme, ****
PLACEHOLDER = re.compile(r"(?i)\.\.\.|…|[<>{}\[\]]|\$\(|x{4,}|\*{3,}|0{6,}|example|sample|your[_-]|placeholder|"
                         r"dummy|fake|redacted|changeme|change[_-]me|replace[_-]?me|insert[_-]|not[_-]?a[_-]?real|"
                         r"^(?:pass(?:word)?|secret|pwd|token|test|demo)$")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
WRITE_HINT = re.compile(r">|\b(?:write|write_text|writelines|Set-Content|Add-Content|Out-File|tee|cp|copy|mv|move|"
                        r"Copy-Item|Move-Item|New-Item)\b", re.I)
PRIVATE = re.compile(r"(?:^|[\\/\s\"'])private[\\/]", re.I)


def placeholder(value: str, kind: str = "") -> bool:
    """A value made for docs or examples, not a real secret."""
    if kind == "private key":  # value: the text after the header; a bare header counts (doctor, half pasted keys)
        return bool(re.search(r"\.\.\.|…|[<{]", value))
    core = re.sub(r"^[A-Za-z]+[_-]", "", value)  # drop a prefix such as ghp_ or sk- before counting characters
    if PLACEHOLDER.search(value) or len(set(core.lower()) - set("-_")) <= 3:
        return True
    return kind == "password or key" and notRandom(value)


def notRandom(value: str) -> bool:
    """A `name: value` value that is no secret: a path or URL, or words joined by - _ . (v2-release-notes)."""
    if "://" in value or re.match(r"^(?:[A-Za-z]:[\\/]|[\\/~.$%])", value):
        return True
    parts = [p for p in re.split(r"[-_.]", value) if p]
    return len(parts) > 1 and all(p.isalpha() or len(p) <= 5 for p in parts)


def scan(text: str) -> list[str]:
    """Kinds of secrets found (no values); example and placeholder values are skipped."""
    found = []
    for name, rx in COMPILED:
        for m in rx.finditer(text):
            if not placeholder(m.group("v") if "v" in rx.groupindex else m.group(0), name):
                found.append(name)
                break
    return found


def written(toolInput: dict) -> str:
    parts = [toolInput.get("content", ""), toolInput.get("new_string", "")]
    edits = toolInput.get("edits")
    parts += [e.get("new_string", "") for e in (edits if isinstance(edits, list) else []) if isinstance(e, dict)]
    return "\n".join(p for p in parts if isinstance(p, str))


def shellHook(data: dict, brain: Path) -> str | None:
    """A shell command that writes a secret into the brain (see the module doc), or None."""
    command = data["tool_input"].get("command") if isinstance(data.get("tool_input"), dict) else None
    if not isinstance(command, str) or not WRITE_HINT.search(command) or PRIVATE.search(command):
        return None
    cwd = data.get("cwd")
    try:
        here = isinstance(cwd, str) and bool(cwd) and (Path(cwd).resolve() == brain or brain in Path(cwd).resolve().parents)
    except OSError:
        here = False
    folded = command.replace("\\", "/").lower()
    if not here and brain.as_posix().lower() not in folded:
        return None
    found = scan(command)
    return blockMessage(found) if found else None


def hook(data: dict, brain: Path = BRAIN) -> str | None:
    """Reason to block, or None."""
    if isinstance(data, dict) and data.get("tool_name") in SHELL_TOOLS:
        return shellHook(data, brain)
    if not isinstance(data, dict) or data.get("tool_name") not in EDIT_TOOLS:
        return None
    toolInput = data.get("tool_input")
    if not isinstance(toolInput, dict) or not isinstance(toolInput.get("file_path"), str):
        return None
    path = Path(toolInput["file_path"])
    if not path.is_absolute():
        path = Path(data["cwd"] if isinstance(data.get("cwd"), str) else ".") / path
    path = path.resolve()
    if path != brain and brain not in path.parents:
        return None
    if "private" in path.relative_to(brain).parts[:-1]:  # secrets are allowed in private/ (never read by agents)
        return None
    found = scan(written(toolInput))
    if not found:
        return None
    return blockMessage(found)


def blockMessage(found: list[str]) -> str:
    return (f"brain: blocked, this looks like a secret ({', '.join(found)}). Secrets go only into a new file in private/. "
            "Tell the user; put it there or save a placeholder like <secret in private/> instead.")


def main() -> None:
    try:
        reason = hook(json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}"))
    except Exception:  # a broken check must not block the agent
        reason = None
    if reason:
        sys.stderr.write(reason + "\n")
        sys.exit(2)
