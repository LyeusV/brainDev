"""brain update; versions, backups and the update notice (used by install/, context/ and doctor/).

Where a new version comes from: the newest published GitHub release of REPO (its brainUpdate<version>.zip, made by
tools/release.py), or once from `--source <brainDev folder or that zip>`. No source is remembered: a remembered path
went stale and broke the update (0.16.0).

Data that can be lost without harm lives in DATA_DIR (K6):
  backups/<brain key>/YYYY-MM-DD-HHmm/   full brain copies, last KEEP_BACKUPS per brain
  update.json                            notice on/off, the last check date per brain, the newest version seen
  update/                                a downloaded release while it is being installed, then removed
"""

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path, PurePosixPath

from core import fsUtil, paths

DATA_DIR = paths.DATA_DIR
BACKUPS = DATA_DIR / "backups"
STATE_FILE = DATA_DIR / "update.json"
KEEP_BACKUPS = 3
VERSION_FILE = "version.txt"  # in <brain>/.brain/
REPO = "LyeusV/brainDev"
API = os.environ.get("BRAIN_RELEASE_API", f"https://api.github.com/repos/{REPO}/releases/latest")  # "": never ask
ZIP_NAME = "brainUpdate{}.zip"
MAX_ZIP, MAX_UNPACKED = 30 * 1024 * 1024, 150 * 1024 * 1024
FAIL_DAYS = 3  # doctor: the daily check has failed this long


def parse(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in version.strip().split("."))
    except ValueError:
        return ()


def installed(brain: Path) -> dict:
    """Fields of <brain>/.brain/version.txt (version, deployed, commit; older deploys also wrote source)."""
    file = brain / ".brain" / VERSION_FILE
    if not file.is_file():
        return {}
    pairs = (line.split(":", 1) for line in fsUtil.readText(file).splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in pairs}


class UpdateError(Exception):
    """Why no update could be read; the text is for the user."""


NO_RELEASE = f"no release is published at github.com/{REPO} yet (or the repo is private)"


def fetch(url: str, timeout: float, limit: int) -> bytes:
    """At most limit bytes of an https address (http only when BRAIN_RELEASE_API is set, for tests)."""
    if not url.startswith("https://") and "BRAIN_RELEASE_API" not in os.environ:
        raise UpdateError("the release has no https address")
    request = urllib.request.Request(url, headers={"User-Agent": "brain", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as r:
            body = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise UpdateError(NO_RELEASE if e.code == 404 else f"GitHub answered {e.code}") from None
    except OSError as e:
        raise UpdateError(f"GitHub could not be reached ({getattr(e, 'reason', e)})") from None
    if len(body) > limit:
        raise UpdateError("the download is too big")
    return body


def release(timeout: float = 10) -> dict:
    """The newest published release: {version, url, sha256}; UpdateError when there is none or it cannot be read."""
    if not API:
        raise UpdateError("the release check is off (BRAIN_RELEASE_API is empty)")
    try:
        data = json.loads(fetch(API, timeout, 2_000_000))
        version = data["tag_name"].removeprefix("v")
        asset = next((a for a in data["assets"] if a["name"] == ZIP_NAME.format(version)), None)
        if not parse(version):
            raise UpdateError(f"the release tag {version[:20]!r} is not a version")
        if asset is None:
            raise UpdateError(f"release {version} has no {ZIP_NAME.format(version)}")
        kind, _, digest = (asset.get("digest") or "").partition(":")
        return {"version": version, "url": asset["browser_download_url"], "sha256": digest if kind == "sha256" else ""}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UpdateError("GitHub's answer could not be read") from None


def sourceRoot(folder: Path) -> Path:
    """The brainDev root in folder: itself, or its only subfolder (a zip often has one top folder)."""
    subs = [d for d in folder.iterdir() if d.is_dir()]
    for root in [folder, *(subs if len(subs) == 1 else [])]:
        if (root / "VERSION").is_file() and (root / "runtime" / "brain.py").is_file():
            return root
    raise UpdateError(f"{folder} is not a brainDev folder or an update zip (no VERSION and runtime/brain.py)")


def unpack(archive: Path, folder: Path) -> None:
    """The zip into folder; refuses names that lead out of it, links, and a size no brain update has."""
    try:
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise UpdateError("the zip is too big")
            for i in z.infolist():
                name = i.filename.replace("\\", "/")
                if name.startswith("/") or ":" in name or ".." in PurePosixPath(name).parts or stat.S_ISLNK(i.external_attr >> 16):
                    raise UpdateError(f"the zip has an unsafe name: {name[:80]}")
            z.extractall(folder)
    except (zipfile.BadZipFile, EOFError, NotImplementedError):
        raise UpdateError(f"{archive.name} is not a readable zip") from None


@contextmanager
def opened(source: str | None, found: dict | None = None):
    """The brainDev root to install from: --source (a folder as it is, a zip unpacked), else the release. What is
    unpacked goes to DATA_DIR/update/ and is removed at the end."""
    if source and Path(source).is_dir():
        yield sourceRoot(Path(source).resolve())
        return
    if source and not Path(source).is_file():
        raise UpdateError(f"{source} does not exist")
    base = DATA_DIR / "update"
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(dir=base))
    try:
        archive = Path(source) if source else work / "release.zip"
        if not source:
            body = fetch(found["url"], 60, MAX_ZIP)
            if found["sha256"] and hashlib.sha256(body).hexdigest() != found["sha256"]:
                raise UpdateError("the download does not match GitHub's checksum; nothing was changed")
            archive.write_bytes(body)
        (work / "files").mkdir()
        unpack(archive, work / "files")
        yield sourceRoot(work / "files")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        try:
            base.rmdir()  # no residue; stays while another update runs
        except OSError:
            pass


# ---- update notice (SessionStart, at most once a day) ----

def loadState() -> dict:
    try:
        return json.loads(fsUtil.readText(STATE_FILE))
    except (OSError, ValueError):
        return {}


def saveState(state: dict) -> None:
    fsUtil.atomicWrite(STATE_FILE, json.dumps(state, indent=2))


def setNotice(on: bool) -> None:
    state = loadState()
    state["noticeOff"] = not on
    saveState(state)


def noteCheck(newest: str = "", error: str = "") -> None:
    """Keep the result of a check for the doctor. No published release yet is no failure."""
    state = loadState()
    state.pop("source", None)  # before 0.16.0
    if error and error != NO_RELEASE:
        state["failing"] = {"since": f"{date.today():%Y-%m-%d}", **state.get("failing", {}), "error": error}
    else:
        state.pop("failing", None)
        state["newest"] = newest
    saveState(state)


def notice(brain: Path, now: datetime | None = None) -> str:
    """One line if a newer version exists; checks at most once a day per brain. Never raises."""
    try:
        state = loadState()
        today = f"{(now or datetime.now()):%Y-%m-%d}"
        checked = state.setdefault("checked", {})
        if not API or state.get("noticeOff") or checked.get(str(brain)) == today:
            return ""
        checked[str(brain)] = today
        saveState(state)
        try:
            new = release(timeout=2)["version"]
        except UpdateError as e:
            noteCheck(error=str(e))
            return ""
        noteCheck(new)
        have = installed(brain).get("version", "0")
        if parse(new) > parse(have):
            return f"brain: new version {new} available (installed {have}); tell the user once: say 'update my brain'."
    except Exception:  # a notice must never break session start
        pass
    return ""


def health(brain: Path, today: date) -> tuple[str, str] | None:
    """For the doctor, without the network: (level, message) when the daily check keeps failing or a newer version was seen."""
    state = loadState()
    if state.get("noticeOff"):
        return None
    failing = state.get("failing")
    if isinstance(failing, dict):
        try:
            days = (today - date.fromisoformat(failing.get("since", ""))).days
        except ValueError:
            days = 0
        if days >= FAIL_DAYS:
            return "warn", f"the daily update check has failed since {failing['since']}: {failing.get('error')} (brain update --check)"
    have, new = installed(brain).get("version", "0"), state.get("newest") or ""
    if parse(new) > parse(have):
        return "remind", f"new brain version {new} (installed {have}): brain update"
    return None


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
            shutil.rmtree(old, **fsUtil.RMTREE_READONLY)  # a git brain's backup has read-only objects
    return dst


# ---- brain update ----

def run(brain: Path, source: str | None, check: bool, force: bool, notice: str | None) -> None:
    """brain update: install the newest release (or --source) with that version's own brain.py."""
    if notice:
        setNotice(notice == "on")
        print(f"update notice {notice}")
        return
    have = installed(brain).get("version", "0")
    try:
        found = None if source else release()
        if found:
            noteCheck(found["version"])
            if parse(found["version"]) <= parse(have) and not force:  # nothing to download
                print(f"installed {have}, newest release {found['version']}: up to date")
                return
        with opened(source, found) as root:
            new = fsUtil.readText(root / "VERSION").strip()
            if not parse(new):
                raise UpdateError(f"bad version text: {new[:20]!r}")
            if found and new != found["version"]:
                raise UpdateError(f"the zip of release {found['version']} holds version {new[:20]}; nothing was changed")
            isNew = parse(new) > parse(have)
            print(f"installed {have}, source {new}: " + ("new version available" if isNew else "up to date"), flush=True)
            if not isNew and not force:
                return
            cmd = [sys.executable, str(root / "runtime" / "brain.py"), "deploy", str(brain)] + (["--check"] if check else [])
            code = subprocess.run(cmd).returncode
    except UpdateError as e:
        if not source:
            noteCheck(error=str(e))
        sys.exit(f"could not check for updates: {e}. This does not mean you are up to date.")
    sys.exit(code)
