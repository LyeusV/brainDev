"""Find secrets (passwords, keys, tokens) before they land in notes.

  python .brain/hooks/preToolUse.py   Claude PreToolUse hook (Write|Edit|MultiEdit|Bash|PowerShell): blocks writes
                                  into the brain that contain a secret; reads hook JSON from stdin, exit 2 = block
Shell commands: blocked only when the command text holds a secret and writes into the brain outside private/: a write
target (`> x`, `| tee x`, Set-Content/Out-File x, cp/mv destination, open(x, 'w'), Path(x).write_text) inside the brain,
or a script write call (.write(, print(file=, open(.., 'w')) without a readable target, run in the brain or naming a
brain path outside private/. `2>&1`, `> /dev/null` and words in a commit message are no write. A guess from the
text: a script that reads the secret from elsewhere is missed. Linked projects run this hook only for Write/Edit (Bash there is too frequent).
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

from core import fsUtil, paths
from safety import textClean

BRAIN = paths.ROOT
RAND = r"(?=[A-Za-z0-9_-]{0,200}\d)"  # a real key mixes in digits: "sk-learn-is-a-library" is no key
# Every pattern is linear: a name or prefix starts only where the character run starts (lookbehind on the whole run
# class, not just letters), lookaheads are bounded and nested repeats are capped. A lazy prefix that could restart
# after every - . _ made the scan quadratic (review 6 bug 11: 400 KB of "-" took minutes).
SECRET_NAME = (r"(?<![A-Za-z0-9_.-])[A-Za-z0-9_.-]*?(?:password|passwd|pwd|şifre|sifre|parola|secret|token|"
               r"api[_ -]?key|access[_-]?key|account[_-]?key|private[_-]?key)(?:[_-][A-Za-z0-9]+){0,4}")  # DB_PASSWORD
VALUE = r"[^\s\"'`<>()]"  # a value ends at a quote, space, bracket: getToken(user1) is a call
PATTERNS = [  # (kind, regex); a group named v is the value the placeholder check looks at (else the whole match)
    ("private key", r"-----BEGIN [A-Z ]{0,40}PRIVATE KEY(?: BLOCK)?-----(?P<v>[^-]{0,60})"),
    ("AWS key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("GitHub token", r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("GitLab token", r"\bglpat-[A-Za-z0-9_-]{20,}"),
    ("Anthropic key", r"(?<![A-Za-z0-9_-])sk-ant-" + RAND + r"[A-Za-z0-9_-]{20,}"),
    ("OpenAI key", r"(?<![A-Za-z0-9_-])sk-(?!ant-)" + RAND + r"[A-Za-z0-9_-]{20,}"),  # also sk-proj-, sk-svcacct-
    ("Stripe key", r"\b[sr]k_(?:live|test)_[A-Za-z0-9]{16,}"),
    ("Slack token", r"\b(?:xox[abposr]|xapp)-[A-Za-z0-9-]{10,}"),
    ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}"),
    ("Hugging Face token", r"\bhf_[A-Za-z0-9]{30,}"),
    ("npm token", r"\bnpm_[A-Za-z0-9]{36}"),
    ("JWT", r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    ("bearer token", r"(?i)\bbearer[ \t]{1,10}(?P<v>(?=[A-Za-z0-9._~+/-]{0,200}\d)[A-Za-z0-9._~+/-]{20,}=*)"),
    ("password in URL", r"(?<![A-Za-z0-9+.-])[a-z][a-z0-9+.-]{0,30}://[^\s:/@]{1,200}:(?P<v>[^\s:/@]{3,200})@[^\s/]"),
    ("password or key", r"(?i)" + SECRET_NAME + r"[\"']?[ \t]{0,10}[:=][ \t]{0,10}[\"']?"
                        r"(?P<v>(?=" + VALUE + r"{0,200}\d)(?=" + VALUE + r"{0,200}[A-Za-z])" + VALUE + r"{10,})"),
]
COMPILED = [(name, re.compile(p)) for name, p in PATTERNS]
CHUNK, OVERLAP = 4000, 400  # scan(): piece size and overlap
# docs and examples: sk-..., <your-key>, xxxx, AKIAIOSFODNN7EXAMPLE, YOUR_TOKEN, ${TOKEN}, changeme, ****
PLACEHOLDER = re.compile(r"(?i)\.\.\.|…|[<>{}\[\]]|\$\(|x{4,}|\*{3,}|0{6,}|example|sample|your[_-]|placeholder|"
                         r"dummy|fake|redacted|changeme|change[_-]me|replace[_-]?me|insert[_-]|not[_-]?a[_-]?real|"
                         r"^(?:pass(?:word)?|secret|pwd|token|test|demo)$")
EDIT_TOOLS = {"Write", "Edit", "MultiEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}
TARGET = r"(\"[^\"\n]{1,400}\"|'[^'\n]{1,400}'|[^\s;|&<>()\"']{1,400})"  # one path argument
WRITE_TARGETS = [re.compile(p, re.I) for p in (  # shell forms whose argument is the file written
    r"(?<![-=<>&0-9])[0-9]?>>?(?![&=>])[ \t]{0,10}" + TARGET,  # > x, >> x, 2> x; not 2>&1, >=, ->
    r"\|[ \t]{0,10}tee\b(?:[ \t]{1,10}-{1,2}[A-Za-z-]{1,20})*[ \t]{1,10}" + TARGET,
    r"\b(?:Set-Content|Add-Content|Out-File)\b(?:[ \t]{1,10}-(?:Literal)?(?:File)?Path)?[ \t]{1,10}(?!-)" + TARGET,
    r"\bopen\([ \t]{0,10}" + TARGET + r"[ \t]{0,10},[ \t]{0,10}(?:mode[ \t]{0,3}=[ \t]{0,3})?[\"'][wax]",
    r"\bPath\([ \t]{0,10}" + TARGET + r"[ \t]{0,10}\)[ \t]{0,10}\.[ \t]{0,10}write_(?:text|bytes)\b",
)]
COPY = re.compile(r"(?:^|[;&|\n(]|\bxargs)[ \t]{0,10}(?:cp|mv|copy|move|Copy-Item|Move-Item)\b([^;&|\n]{0,2000})", re.I)
ARG = re.compile(r"\"[^\"\n]*\"|'[^'\n]*'|\S+")
NULL_TARGETS = {"/dev/null", "$null", "nul", "null", "/dev/stdout", "/dev/stderr"}
CODE_WRITE = re.compile(r"\.write\(|\bwrite_(?:text|bytes)\(|\bwritelines\(|\bprint\([^)\n]{0,2000}\bfile[ \t]{0,3}=|"
                        r"\bopen\([^)\n]{0,2000},[ \t]{0,10}(?:mode[ \t]{0,3}=[ \t]{0,3})?[\"'][wax]|"
                        r"\b(?:Set-Content|Add-Content|Out-File|New-Item|WriteAllText)\b", re.I)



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


def chunks(text: str):
    """The text in overlapping pieces of CHUNK characters: a safety net that keeps any one regex run short even on a
    5 MB capture; OVERLAP is longer than any secret, so one cut in half is still whole in the next piece."""
    if len(text) <= CHUNK:
        yield text
        return
    for i in range(0, len(text), CHUNK - OVERLAP):
        yield text[i:i + CHUNK]
        if i + CHUNK >= len(text):
            return


def scan(text: str) -> list[str]:
    """Kinds of secrets found (no values); example and placeholder values are skipped. Invisible characters are
    removed first: `ghp_\u200b...` must not hide a token (2026-12-17 report)."""
    text = textClean.clean(text)
    found = []
    for name, rx in COMPILED:
        if any(not placeholder(m.group("v") if "v" in rx.groupindex else m.group(0), name)
               for piece in chunks(text) for m in rx.finditer(piece)):
            found.append(name)
    return found


def written(toolInput: dict) -> str:
    parts = [toolInput.get("content", ""), toolInput.get("new_string", "")]
    edits = toolInput.get("edits")
    parts += [e.get("new_string", "") for e in (edits if isinstance(edits, list) else []) if isinstance(e, dict)]
    return "\n".join(p for p in parts if isinstance(p, str))


def unquote(arg: str) -> str:
    return arg[1:-1] if len(arg) > 1 and arg[0] == arg[-1] and arg[0] in "\"'" else arg


def normPath(text: str) -> str:
    """Lower case, forward slashes, Git Bash /c/x as c:/x."""
    text = text.replace("\\", "/").lower()
    return re.sub(r"^/([a-z])/", r"\1:/", text)


def writeTargets(command: str) -> list[str]:
    """Paths the command writes to, as far as the text shows: redirects (not 2>&1 or /dev/null), | tee, Set-Content,
    Add-Content, Out-File, cp/mv/Copy-Item/Move-Item destination, open(path, 'w'), Path(path).write_text."""
    targets = [unquote(m.group(1)) for rx in WRITE_TARGETS for m in rx.finditer(command)]
    for m in COPY.finditer(command):
        args = [unquote(a) for a in ARG.findall(m.group(1)) if not a.startswith("-")]
        if len(args) >= 2:
            targets.append(args[-1])
    return [t for t in targets if t and t.lower() not in NULL_TARGETS]


def inBrain(path: str, base: Path | None, brain: Path) -> bool | None:
    """True: the path is in the brain and not in private/; False: elsewhere or in private/; None: cannot tell (a
    relative path without a usable cwd, a $variable)."""
    norm, root = normPath(path), normPath(brain.as_posix()).rstrip("/")
    if re.match(r"^[a-z]:/.*~\d", norm):  # a Windows short name (C:/Users/SOMEON~1/...)
        try:
            norm = normPath(Path(norm).resolve().as_posix())
        except (OSError, ValueError):
            pass
    if norm == root or norm.startswith(root + "/"):
        rel = norm[len(root):].strip("/").split("/")
        return "private" not in [x.lower() for x in rel[:-1]]
    if re.match(r"^(?:[a-z]:/|/|~)", norm):
        return False  # another absolute path
    if "$" in norm or "%" in norm:
        return None
    if base is None:
        return False  # a relative path outside the brain's folder
    try:
        full = (base / path).resolve()
    except (OSError, ValueError):
        return None
    if full != brain and brain not in full.parents:
        return False
    return not fsUtil.isPrivate(full.relative_to(brain).as_posix())


def writesIntoBrain(command: str, cwd, brain: Path) -> bool:
    """The command writes into the brain outside private/ (see the module doc). Decided by the write targets; a
    script that writes without a readable target (open(p, 'w') with a variable) counts if it runs in the brain or
    names a brain path outside private/."""
    try:
        here = isinstance(cwd, str) and bool(cwd) and (Path(cwd).resolve() == brain or brain in Path(cwd).resolve().parents)
    except OSError:
        here = False
    base = Path(cwd).resolve() if here else None
    results = [inBrain(t, base, brain) for t in writeTargets(command)]
    if any(results) or (here and None in results):
        return True
    if not CODE_WRITE.search(command) or (results and None not in results):
        return False  # no write call, or every write target is known and outside the brain (or in private/)
    folded = re.sub(r"(?<![\w.])/([a-z])/", r"\1:/", command.replace("\\", "/").lower())
    root = re.escape(normPath(brain.as_posix()).rstrip("/"))
    mentions = ["private" not in m.group(1).lower().split("/")[:-1]
                for m in re.finditer(root + r"(?![^/\s\"'`;|&<>)])((?:/[^\s\"'`;|&<>)]{0,400})?)", folded)]
    if mentions:  # brain paths in the text (C:/x/brain/..., /c/x/brain/...; not a sibling such as brainBackup)
        return any(mentions)
    return here


def shellHook(data: dict, brain: Path) -> str | None:
    """A shell command that writes a secret into the brain (see the module doc), or None."""
    command = data["tool_input"].get("command") if isinstance(data.get("tool_input"), dict) else None
    if not isinstance(command, str):
        return None
    found = scan(command)
    if not found or not writesIntoBrain(command, data.get("cwd"), brain):
        return None
    return blockMessage(found)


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
    if fsUtil.isPrivate(path.relative_to(brain).as_posix()):  # secrets are allowed in private/ (never read by agents)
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
