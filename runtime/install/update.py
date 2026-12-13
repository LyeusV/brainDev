"""brain update; versions, backups and the update notice (used by install/, context/ and doctor/).

Data that can be lost without harm lives in DATA_DIR (K6):
  backups/<brain key>/YYYY-MM-DD-HHmm/   full brain copies, last KEEP_BACKUPS per brain
  update.json                            notice on/off and the last check date per brain
"""

import hashlib
import json
import shutil
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

from core import paths

DATA_DIR = paths.DATA_DIR
BACKUPS = DATA_DIR / "backups"
STATE_FILE = DATA_DIR / "update.json"
KEEP_BACKUPS = 3
VERSION_FILE = "version.txt"  # in <brain>/.brain/


def parse(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in version.strip().split("."))
    except ValueError:
        return ()


def installed(brain: Path) -> dict:
    """Fields of <brain>/.brain/version.txt (version, deployed, commit, source)."""
    file = brain / ".brain" / VERSION_FILE
    if not file.is_file():
        return {}
    pairs = (line.split(":", 1) for line in file.read_text(encoding="utf-8").splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in pairs}


def sourceVersion(source: str, timeout: float = 5) -> str:
    """VERSION from a brainDev folder or a URL. Raises OSError/ValueError if it cannot be read."""
    if source.startswith(("http://", "https://")):
        with urllib.request.urlopen(source, timeout=timeout) as r:
            text = r.read(100).decode("utf-8")
    else:
        text = (Path(source) / "VERSION").read_text(encoding="utf-8")
    if not parse(text):
        raise ValueError(f"bad version text: {text.strip()[:20]!r}")
    return text.strip()


def compare(brain: Path, source: str | None = None, timeout: float = 5) -> tuple[str, str, str]:
    """Return (state, installed version, source version); state: new, current or error:<reason>."""
    have = installed(brain).get("version", "0")
    source = source or installed(brain).get("source")
    if not source:
        return "error:no source known, give --source", have, ""
    try:
        new = sourceVersion(source, timeout)
    except (OSError, ValueError) as e:
        return f"error:{e}", have, ""
    return ("new" if parse(new) > parse(have) else "current"), have, new


# ---- update notice (SessionStart, at most once a day) ----

def loadState() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def saveState(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def setNotice(on: bool) -> None:
    state = loadState()
    state["noticeOff"] = not on
    saveState(state)


def notice(brain: Path, now: datetime | None = None) -> str:
    """One line if a newer version exists; checks at most once a day per brain. Never raises."""
    try:
        state = loadState()
        today = f"{(now or datetime.now()):%Y-%m-%d}"
        checked = state.setdefault("checked", {})
        if state.get("noticeOff") or checked.get(str(brain)) == today:
            return ""
        checked[str(brain)] = today
        saveState(state)
        status, have, new = compare(brain, timeout=2)
        if status == "new":
            return f"brain: new version {new} available (installed {have}); tell the user once: say 'update my brain'."
    except Exception:  # a notice must never break session start
        pass
    return ""


# ---- backups ----

def backupDir(brain: Path) -> Path:
    key = hashlib.sha1(str(brain.resolve()).lower().encode()).hexdigest()[:8]
    return BACKUPS / f"{brain.name}-{key}"


def backups(brain: Path) -> list[Path]:
    """Backups of this brain, newest first."""
    root = backupDir(brain)
    return sorted((p for p in root.iterdir() if p.is_dir()), reverse=True) if root.is_dir() else []


def backup(brain: Path, protect: Path | None = None) -> Path:
    """Copy the whole brain, keep the newest KEEP_BACKUPS (never removes `protect`). Returns the new backup folder."""
    root = backupDir(brain)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    dst, n = root / stamp, 2
    while dst.exists():
        dst, n = root / f"{stamp}-{n}", n + 1
    shutil.copytree(brain, dst)
    for old in backups(brain)[KEEP_BACKUPS:]:
        if old != protect:
            shutil.rmtree(old)
    return dst


# ---- brain update ----

def run(brain: Path, source: str | None, check: bool, force: bool, notice: str | None) -> None:
    """brain update: check the source version and deploy it with the source's own brain.py."""
    if notice:
        setNotice(notice == "on")
        print(f"update notice {notice}")
        return
    state, have, new = compare(brain, source)
    source = source or installed(brain).get("source")
    if state.startswith("error:"):
        sys.exit(f"could not check for updates ({state[6:]}); this does not mean you are up to date.")
    print(f"installed {have}, source {new}: " + ("new version available" if state == "new" else "up to date"), flush=True)
    if source.startswith(("http://", "https://")):
        if state == "new":
            print("get the new brainDev (git pull), then: brain update --source <brainDev folder>")
        return
    if state != "new" and not force:
        return
    entry = next((Path(source) / d / "brain.py" for d in ("runtime", "src") if (Path(source) / d / "brain.py").is_file()), None)
    if entry is None:  # runtime/ is the layout since 0.3.1; src/ the older one
        sys.exit(f"error: no brain.py in {source}/runtime or {source}/src; check --source.")
    cmd = [sys.executable, str(entry), "deploy", str(brain)] + (["--check"] if check else [])
    sys.exit(subprocess.run(cmd).returncode)
