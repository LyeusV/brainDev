"""brain update; versions, backups and the update notice (used by install/, context/ and doctor/).

Where a new version comes from: a published GitHub release of REPO and nothing else, the newest one or (--to) one between
the installed and the newest; its files are the source archive GitHub makes of the release's tag.

Data that can be lost without harm lives in DATA_DIR (K6):
  backups/<brain key>/YYYY-MM-DD-HHmm/   full brain copies, last KEEP_BACKUPS per brain, and the last one of another version
  backups/<brain key>/unfinished.json    while an update runs: its backup, and what version.txt said (unfinished)
  update.json                            notice on/off, the last look (when, answered or not), the newest version seen, the
                                         last day each brain (path) was used
  update/                                a downloaded release while it is being installed, then removed
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from contextlib import contextmanager, suppress
from datetime import date, datetime, timedelta
from pathlib import Path

from core import fsUtil, paths

DATA_DIR = paths.DATA_DIR
BACKUPS = DATA_DIR / "backups"
STATE_FILE = DATA_DIR / "update.json"
KEEP_BACKUPS = 3
UNFINISHED = "unfinished.json"
PARTIAL = ".partial"  # a backup that is still being copied, or was interrupted
VERSION_FILE = "version.txt"  # in <brain>/.brain/
REPO = "LyeusV/brainDev"
API = os.environ.get("BRAIN_RELEASE_API", f"https://api.github.com/repos/{REPO}/releases/latest")  # "": never ask
MAX_ZIP, MAX_UNPACKED = 30 * 1024 * 1024, 150 * 1024 * 1024
GONE_DAYS = 30  # what brain keeps on this computer for a brain that is gone goes after this
FAIL_DAYS = 3  # doctor: the check has failed this long
LOOK_EVERY, RETRY = timedelta(hours=4), timedelta(minutes=30)  # for a new version: after an answer, after none
WAIT = 1.5  # seconds a session start gives the answer, counted from the question
MINUTE = "%Y-%m-%dT%H:%M"
LOOKING, STARTED = None, 0.0  # the look of this process (a thread), and since when
CHANGING = threading.Lock()  # update.json: that thread and the others


def parse(version: str) -> tuple[int, ...]:
    try:
        return tuple(int(p) for p in version.strip().split("."))
    except ValueError:
        return ()


def installed(brain: Path) -> dict:
    """Fields of <brain>/.brain/version.txt (version, deployed, commit; older deploys also wrote source)."""
    pairs = (line.split(":", 1) for line in versionText(brain).splitlines() if ":" in line)
    return {k.strip(): v.strip() for k, v in pairs}


def versionText(brain: Path) -> str:
    """version.txt; "" when it is missing or damaged (then the version is unknown: any release is newer)."""
    try:
        return fsUtil.readText(brain / ".brain" / VERSION_FILE).replace("\0", "")
    except (OSError, UnicodeDecodeError):
        return ""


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
            if url.startswith("https://") and not r.url.startswith("https://"):
                raise UpdateError("the download left https")
            body = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        raise UpdateError(NO_RELEASE if e.code == 404 else f"GitHub answered {e.code}") from None
    except OSError as e:
        raise UpdateError(f"GitHub could not be reached ({getattr(e, 'reason', e)})") from None
    if len(body) > limit:
        raise UpdateError("the download is too big")
    return body


def release(timeout: float = 10, version: str = "") -> dict:
    """The newest published release, or the one of that version: {version, url}; UpdateError when there is none or it cannot
    be read."""
    if not API:
        raise UpdateError("the release check is off (BRAIN_RELEASE_API is empty)")
    try:
        url = f"{API.removesuffix('/latest')}/tags/v{version}" if version else API
        data = json.loads(fetch(url, timeout, 2_000_000))
        version = data["tag_name"].removeprefix("v")
        if not parse(version):
            raise UpdateError(f"the release tag {version[:20]!r} is not a version")
        return {"version": version, "url": str(data["zipball_url"])}
    except (ValueError, KeyError, TypeError, AttributeError):
        raise UpdateError("GitHub's answer could not be read") from None


def unpack(archive: Path, folder: Path) -> Path:
    """GitHub's archive into folder; returns the brainDev root (its one top folder). extractall drops drive letters and
    `..` from names and writes links as plain files, so nothing lands outside folder."""
    try:
        with zipfile.ZipFile(archive) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                raise UpdateError("the release is too big")
            z.extractall(folder)
    except (zipfile.BadZipFile, EOFError, NotImplementedError):
        raise UpdateError("the download is damaged; nothing was changed") from None
    roots = [d for d in folder.iterdir() if (d / "VERSION").is_file() and (d / "runtime" / "brain.py").is_file()]
    if len(roots) != 1:
        raise UpdateError("the release does not hold brainDev; nothing was changed")
    return roots[0]


@contextmanager
def opened(found: dict):
    """The files of the release, unpacked in DATA_DIR/update/ and removed at the end."""
    base = DATA_DIR / "update"
    base.mkdir(parents=True, exist_ok=True)
    for old in base.iterdir():  # of an update that was killed
        if time.time() - old.stat().st_mtime > 3600:
            shutil.rmtree(old, ignore_errors=True)
    work = Path(tempfile.mkdtemp(dir=base))
    try:
        archive = work / "release"
        archive.write_bytes(fetch(found["url"], 60, MAX_ZIP))
        yield unpack(archive, work / "files")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        try:
            base.rmdir()  # no residue; stays while another update runs
        except OSError:
            pass


# ---- update notice (new sessions and the page) ----

def loadState() -> dict:
    try:
        data = json.loads(fsUtil.readText(STATE_FILE))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def saveState(state: dict) -> None:
    fsUtil.atomicWrite(STATE_FILE, json.dumps(state, indent=2))


def gone(brain: Path) -> bool:
    """The brain was deleted or moved: its folder is not there, though its drive is."""
    return not brain.is_dir() and Path(brain.anchor or ".").exists()


def forget(brain: Path) -> None:
    state = loadState()
    if isinstance(state.get("checked"), dict) and state["checked"].pop(str(brain), None) is not None:
        saveState(state)


def setNotice(on: bool) -> None:
    with CHANGING:
        state = loadState()
        state["noticeOff"] = not on
        saveState(state)


def noteCheck(newest: str = "", error: str = "", now: datetime | None = None) -> None:
    """Keep the result of a check. No published release yet is no failure."""
    failed = bool(error) and error != NO_RELEASE
    with CHANGING:
        state = loadState()
        if failed:
            state["failing"] = {"since": f"{date.today():%Y-%m-%d}", **(was if isinstance(was := state.get("failing"), dict) else {}), "error": error}
        else:
            state.pop("failing", None)
            state["newest"] = newest
        state["tried"], state["answered"] = f"{now or datetime.now():{MINUTE}}", not failed
        saveState(state)


def due(state: dict, now: datetime) -> bool:
    """Time for another look: LOOK_EVERY after an answer, RETRY after none (a look that was killed is none either)."""
    if not API or state.get("noticeOff"):
        return False
    try:
        since = now - datetime.strptime(state["tried"], MINUTE)
    except (KeyError, TypeError, ValueError):
        return True
    return not timedelta(0) <= since < (LOOK_EVERY if state.get("answered") else RETRY)


def look(now: datetime | None = None) -> None:
    """Ask GitHub for the newest release and keep the answer. Never raises."""
    with suppress(Exception):
        try:
            found = {"newest": release(timeout=10)["version"]}
        except UpdateError as e:
            found = {"error": str(e)}
        noteCheck(**found, now=now)


def lookAhead(now: datetime | None = None) -> None:
    """If it is time for a look, start it beside everything else (a session start and the page never wait for the network
    longer than WAIT). Never raises."""
    global LOOKING, STARTED
    with suppress(Exception):
        now = now or datetime.now()
        with CHANGING:
            state = loadState()
            if not due(state, now):
                return
            state["tried"], state["answered"] = f"{now:{MINUTE}}", False  # others that start now do not ask too
            saveState(state)
        LOOKING, STARTED = threading.Thread(target=look, args=(now,), daemon=True), time.monotonic()
        LOOKING.start()


def newer(brain: Path) -> str:
    """The newest version seen, when it is newer than the installed one; "" when the notice is off."""
    state = loadState()
    new = str(state.get("newest") or "")
    return new if not state.get("noticeOff") and parse(new) > parse(installed(brain).get("version", "0")) else ""


def sweepGone(brain: Path, now: datetime) -> None:
    """Once a day: this brain was used today; what is kept here for brains that are gone for long goes."""
    today, old = f"{now:%Y-%m-%d}", f"{now - timedelta(days=GONE_DAYS):%Y-%m-%d}"
    with CHANGING:
        state = loadState()
        checked = state["checked"] = state["checked"] if isinstance(state.get("checked"), dict) else {}
        if checked.get(str(brain)) == today:
            return
        checked[str(brain)] = today
        away = [p for p, day in checked.items() if str(day) < old and gone(Path(p))]
        for path in away:
            del checked[path]
        saveState(state)
    for path in away:
        from install import remove  # noqa: PLC0415  (only now and then)
        remove.dropData(Path(path))


def notice(brain: Path, now: datetime | None = None, fresh: bool = True) -> str:
    """One line if the last update was cut short, or, in a new session (fresh) that is no routine, if a newer version is
    out: in every one until it is installed. Never raises."""
    try:
        if unfinished(brain):
            return "brain: its last update or rollback was cut short; tell the user to run `brain update --force`."
        now = now or datetime.now()
        if not API or loadState().get("noticeOff"):
            return ""
        with suppress(Exception):  # it cannot be written: what is known is told all the same
            sweepGone(brain, now)
        if not fresh or os.environ.get("BRAIN_ROUTINE"):
            return ""
        lookAhead(now)
        if LOOKING:
            LOOKING.join(max(0, STARTED + WAIT - time.monotonic()))
            if LOOKING.is_alive() and not os.environ.get("BRAIN_NO_BACKGROUND"):  # it would end with this process
                import host  # noqa: PLC0415
                host.detach(["-I", str(paths.RUNTIME / "brain.py"), "update", "--look", "--brain", str(brain)])
        if new := newer(brain):
            return (f"brain: new version {new} available (installed {installed(brain).get('version', '0')}); "
                    "tell the user once: say 'update my brain'.")
    except Exception:  # a notice must never break session start
        pass
    return ""


def health(brain: Path, today: date) -> tuple[str, str] | None:
    """For the doctor, without the network: (level, message) when the check keeps failing or a newer version was seen."""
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
            return "warn", f"the update check has failed since {failing['since']}: {failing.get('error')} (brain update --check)"
    have, new = installed(brain).get("version", "0"), str(state.get("newest") or "")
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
    return sorted((p for p in root.iterdir() if p.is_dir() and p.suffix != PARTIAL), reverse=True) if root.is_dir() else []


def copyBrain(brain: Path, to: Path, skip: tuple = ()) -> list[str]:
    """Copy the brain's files to a new folder; returns the links, which are not followed (their target is not the brain's,
    and may be gone). A file that vanishes meanwhile (git's own, a temp file) is no error."""
    links = []

    def ignore(folder, names):
        out = {n for n in names if n in skip or (n.startswith(fsUtil.TEMP_PREFIX) and n.endswith(fsUtil.TEMP_SUFFIX))}
        for n in set(names) - out:
            if fsUtil.isLink(Path(folder, n)):
                out.add(n)
                links.append(os.path.relpath(os.path.join(folder, n), fsUtil.longPath(brain)).replace("\\", "/"))
        return out

    def copy(src, dst):
        try:
            shutil.copy2(src, dst)
        except FileNotFoundError:
            if os.path.lexists(src):
                raise
    shutil.copytree(fsUtil.longPath(brain), fsUtil.longPath(to), ignore=ignore, copy_function=copy)
    return sorted(links)


def backup(brain: Path, protect: Path | None = None) -> Path:
    """Copy the whole brain, keep the newest KEEP_BACKUPS (never removes `protect`). Returns the new backup folder.
    It gets its name only when it is complete; one that cannot be completed stops the caller."""
    root = backupDir(brain)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    dst, n = root / stamp, 2
    while dst.exists():
        dst, n = root / f"{stamp}-{n}", n + 1
    drop = lambda p: shutil.rmtree(fsUtil.longPath(p), **fsUtil.RMTREE_READONLY)  # noqa: E731  (git's objects are read-only)
    for old in root.glob(f"*{PARTIAL}"):
        drop(old)
    part = root / (dst.name + PARTIAL)
    for attempt in range(2):
        try:
            links = copyBrain(brain, part)
            break
        except OSError as e:  # shutil.Error too: a file in use or changing; once more
            if part.exists():
                drop(part)
            if attempt:
                sys.exit(f"error: the backup could not be completed, so nothing was changed: {str(e)[:500]}")
            time.sleep(1)
    fsUtil.replace(part, dst)
    if links:
        print(f"note: links are not in the backup: {', '.join(links[:5])}{' ...' if len(links) > 5 else ''}")
    found, version = backups(brain), installed(brain).get("version")
    keep = {*found[:KEEP_BACKUPS], protect, next((b for b in found if installed(b).get("version") != version), None)}
    for old in found:  # the last one of another version: installing this one again and again never pushes it out
        if old not in keep:  # another name first: half a backup is none
            fsUtil.replace(old, gone := old.with_name(old.name + PARTIAL))
            drop(gone)
    return dst


def begun(brain: Path, back: Path | None = None) -> None:
    """An update starts to write; its backup is there. back: a rollback to that backup starts."""
    if back or not unfinished(brain):
        mark = {"backup": (back or backups(brain)[0]).name, "version": None if back else versionText(brain)}
        try:
            fsUtil.atomicWrite(backupDir(brain) / UNFINISHED, json.dumps(mark))
        except OSError as e:
            sys.exit(f"error: nothing was changed: {backupDir(brain) / UNFINISHED} could not be written ({e.strerror})")


def unfinished(brain: Path) -> Path | None:
    """The backup of an update that was cut short (or runs right now), so some program files are new and some old. Trying again
    keeps using it: a new backup would hold the mix. version.txt is written last: once it changed, the update was complete. All
    files as in the backup: it was rolled back, by a version that does not know this mark."""
    try:
        mark = json.loads(fsUtil.readText(backupDir(brain) / UNFINISHED))
        saved = backupDir(brain) / mark["backup"]
        if mark["version"] not in (None, versionText(brain)):
            return None
        old = {f.relative_to(saved): f for f in fsUtil.walkFiles(saved / ".brain", {"__pycache__"})}
        return saved if any(not (brain / rel).is_file() or (brain / rel).read_bytes() != f.read_bytes() for rel, f in old.items()) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def finished(brain: Path) -> None:
    with suppress(OSError):
        (backupDir(brain) / UNFINISHED).unlink(missing_ok=True)


# ---- brain update ----

def chosen(brain: Path, to: str) -> dict:
    """The release of --to. Only forward: an older version does not know the newer one's files and data (that way back is
    `brain rollback`). Exits with the reason when it cannot be installed."""
    to, have = to.strip().removeprefix("v"), installed(brain).get("version", "0")
    if not parse(to):
        sys.exit(f"error: {to[:20]!r} is not a version (like 0.28.1)")
    if parse(to) < parse(have):
        sys.exit(f"error: installed {have} is newer than {to}; update never goes back (brain rollback returns to the version before)")
    if unfinished(brain):
        sys.exit("error: the last update or rollback was cut short; first brain update --force or brain rollback")
    try:
        return release(version=to)
    except UpdateError as e:
        sys.exit(f"error: version {to} was not installed: " + (
            f"it is not published (versions: github.com/{REPO}/releases)" if str(e) == NO_RELEASE else str(e)))


def run(brain: Path, check: bool, force: bool, notice: str | None, to: str | None = None) -> None:
    """brain update: install the newest release (to: that one) with that version's own brain.py."""
    if notice:
        setNotice(notice == "on")
        print(f"update notice {notice}")
        return
    have = installed(brain).get("version", "0")
    try:
        found = chosen(brain, to) if to is not None else release()
        new = found["version"]
        if to is None:
            noteCheck(new)
        isNew = parse(new) > parse(have)
        if parse(new) < parse(have):  # installed from the source, ahead of the last release: never back, also not with --force
            print(f"installed {have} is newer than the newest release {new}: nothing to install")
            return
        print(f"installed {have}, {'newest' if to is None else 'chosen'} release {new}: " + ("new version available" if isNew else "up to date" if to is None else "already installed"), flush=True)
        if not isNew and not force:  # nothing to download
            return
        with opened(found) as root:
            inside = fsUtil.readText(root / "VERSION").strip()
            if inside != new:
                raise UpdateError(f"release {new} holds version {inside[:20]}; nothing was changed")
            cmd = [sys.executable, str(root / "runtime" / "brain.py"), "deploy", str(brain)] + (["--check"] if check else [])
            code = subprocess.run(cmd).returncode
    except UpdateError as e:
        if to is not None:
            sys.exit(f"error: version {new} was not installed: {e}")
        noteCheck(error=str(e))
        sys.exit(f"could not check for updates: {e}. This does not mean you are up to date.")
    sys.exit(code)
