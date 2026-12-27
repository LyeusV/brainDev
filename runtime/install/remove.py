"""brain delete: take a whole brain off this computer, with everything brain wrote outside it.

The user's own act (K17): it lists what goes, then the user types the brain's folder name in a terminal; without a
terminal (an agent, a script) it only lists. Order: linked projects are unlinked, Ctrl+Alt+B, the sync service, the
web page and the PATH entry go, then the data folder (only this brain's part while another brain uses it), last the
brain folder. A project that cannot be unlinked stops it before anything is deleted: its hooks would call a brain that
is gone. Not touched: the GitHub repo, a Drive backup, brains on other machines.
"""

import json
import os
import re
import shutil
import sys
import time
from contextlib import suppress
from pathlib import Path

from capture import hotkey, listener
from clients import link as links
from core import fsUtil, paths
from install import pathSetup, update
from search import index
from sync import service, sync
from undo.store import gone

KEYED = ("search", "undo", "web", "doctor", "notify", "agent")  # DATA_DIR/<name>/<brain key>/
KEY = re.compile(r"^[0-9a-f]{12}$")


def hotkeyOurs(brain: Path) -> bool:
    """Ctrl+Alt+B is set for this brain (its settings, or the start-up shortcut names it)."""
    if sys.platform != "win32":
        return False
    try:
        if links.samePath(json.loads((paths.DATA_DIR / hotkey.SETTINGS).read_text(encoding="utf-8")).get("brain"), brain):
            return True
    except (OSError, ValueError, AttributeError):
        pass
    try:  # the shortcut holds its command as UTF-16 text
        return f"{brain}\\".encode("utf-16-le") in hotkey.STARTUP.read_bytes()
    except OSError:
        return False


def lives(name: str, key: str, known: dict[str, Path]) -> bool:
    """The data folder <name>/<key>/ is of a brain that is still there. The folder does not say where its brain is: one whose path
    is not known counts as living while something in it is newer than GONE_DAYS."""
    if key in known:
        return not update.gone(known[key])
    folder = paths.DATA_DIR / name / key
    if name == "undo" and gone(folder):  # this one says whose it is
        return False
    newest = max((p.stat().st_mtime for p in (folder, *folder.iterdir())), default=0)
    return time.time() - newest < update.GONE_DAYS * 86400


def otherBrains(brain: Path) -> bool:
    """Another brain keeps something in the data folder: one that is still there, or backups (perhaps the last copy of its notes)."""
    checked = update.loadState().get("checked")
    places = [*(checked if isinstance(checked, dict) else ()), *(i["brain"] for i in links.loadLinks().values())]
    known = {index.brainKey(Path(p)): Path(p) for p in places}
    own = index.brainKey(brain)
    if any(lives(name, p.name, known) for name in KEYED for p in (paths.DATA_DIR / name).glob("*") if KEY.match(p.name) and p.name != own):
        return True
    if {p.name for p in update.BACKUPS.glob("*")} - {update.backupDir(brain).name}:
        return True
    if any(not links.samePath(i["brain"], brain) and not update.gone(Path(i["brain"])) for i in links.loadLinks().values()):
        return True
    return (paths.DATA_DIR / hotkey.SETTINGS).is_file() and not hotkeyOurs(brain) if sys.platform == "win32" else False


def ownData(brain: Path) -> list[Path]:
    root, key = paths.DATA_DIR, index.brainKey(brain)
    found = [*(root / name / key for name in KEYED), root / "links" / f"{key}.json", *(root / "locks").glob(f"{key}-*"),
             root / "connect" / f"{key}.json", *(root / "features").glob(f"{key}.*")]
    return [p for p in found if p.exists()]


def dropData(brain: Path) -> None:
    """What the data folder holds of a brain that is gone; its backups stay."""
    for path in ownData(brain):
        with suppress(OSError):
            drop(path, tries=1)


def dataPaths(brain: Path) -> list[Path]:
    """What goes from the data folder: all of it, or this brain's part when another brain uses it."""
    if not paths.DATA_DIR.is_dir():
        return []
    if not otherBrains(brain):
        return [paths.DATA_DIR]
    return ownData(brain) + [p for p in [update.backupDir(brain)] if p.exists()]


def refused(brain: Path) -> str | None:
    """Why this folder must never be deleted as a whole."""
    home = Path.home().resolve()
    if brain == Path(brain.anchor) or brain in home.parents or links.samePath(str(brain), home):
        return "is a drive, your home folder or a folder above it"
    if not paths.DEPLOYED and (brain == paths.ROOT or brain in paths.ROOT.parents):
        return "holds brainDev"
    return None if paths.isBrain(brain) else "is not a brain"


def plan(brain: Path) -> list[str]:
    out = [f"unlink project {p}" for p in links.projectsOf(brain)]
    if hotkeyOurs(brain):
        out.append("switch Ctrl+Alt+B off (listener and start-up shortcut)")
    if (brain / ".git").is_dir():
        out.append("remove the background sync service")
    out.append("take the brain command off the PATH, stop the web page")
    out += [f"delete {p}" + (" (backups, search index, undo)" if p == paths.DATA_DIR else "") for p in dataPaths(brain)]
    return out + [f"delete {brain} with all its notes"]


def drop(path: Path, tries: int = 5) -> None:
    """Delete a file or a folder tree; a program that still holds a file gets a few seconds to let go."""
    for attempt in range(tries):
        try:
            if path.is_dir() and not fsUtil.isLink(path):
                shutil.rmtree(fsUtil.longPath(path), **fsUtil.RMTREE_READONLY)
            elif path.exists():
                path.unlink()
            return
        except OSError:
            if attempt == tries - 1:
                raise
            time.sleep(1)


def delete(brain: Path) -> list[str]:
    """Do it; returns what could not be removed (empty: nothing is left). A project that cannot be unlinked: only that is
    returned and the brain is still whole."""
    brain = brain.resolve()
    if why := refused(brain):
        sys.exit(f"error: nothing deleted: {brain} {why}.")
    left = []

    def step(what: str, fn) -> None:
        try:
            fn()
        except (Exception, SystemExit) as e:  # one part that fails must not keep the others
            left.append(f"{what}: {e}")

    from web import control  # noqa: PLC0415
    data = dataPaths(brain)  # before anything goes: unlink and hotkey off change what it sees
    for project in links.projectsOf(brain):
        if not Path(project).is_dir():
            print(f"note: {project} is not there now; if it comes back, its hook files still name this brain")
            continue
        done = []
        step(f"unlink {project}", lambda p=project: done.append(links.unlink(Path(p), brain)))
        if done == [False]:
            left.append(f"unlink {project}: see above")
    if left:
        return left
    if hotkeyOurs(brain):
        step("Ctrl+Alt+B", lambda: hotkey.run("off", brain))
        if listener.running():
            left.append("the capture listener still runs: sign out and in once")
    if (brain / ".git").is_dir():
        step("sync service", lambda: print(service.remove(brain)))
    from core import features  # noqa: PLC0415
    if features.isOn(brain, "agent"):
        from agent import service as agentService  # noqa: PLC0415
        step("agent connector", lambda: agentService.off(brain))
    step("web page", lambda: control.stop(brain))
    step("PATH", lambda: pathSetup.run("off", brain / paths.RUNTIME_DIR))
    os.chdir(brain.parent)
    update.forget(brain)
    for path in [*data, brain]:
        step(f"delete {path}", lambda p=path: drop(p))
    if brain.is_dir() and not any(brain.iterdir()):
        left[:] = [x for x in left if not x.startswith(f"delete {brain}:")]
        left.append(f"{brain} is empty but open in a terminal: leave the folder there, then delete it")
    return left


def run(brain: Path) -> None:
    if why := refused(brain):
        sys.exit(f"error: nothing deleted: {brain} {why}.")
    print(f"This deletes the brain {brain} for good. There is no undo; the trash and the backups go too.")
    print("\n".join(f"- {line}" for line in plan(brain)))
    if sync.enabled(brain):
        print("Stays: its GitHub repo (and the Drive backup, if any); delete those there yourself. A clone on another "
              "machine is its own copy: run brain delete there too.")
    try:  # EOFError: Windows calls NUL a terminal
        typed = input(f"Type the folder name ({brain.name}) to delete it: ").strip() if sys.stdin.isatty() else None
    except EOFError:
        typed = None
    if typed is None:
        sys.exit("nothing deleted: run brain delete yourself in a terminal; it asks for the brain's name.")
    if typed != brain.name:
        print("nothing deleted")
        return
    left = delete(brain)
    if left and all(x.startswith("unlink ") for x in left):
        sys.exit("nothing deleted, the brain is still there: a project could not be unlinked. Fix its file, then run this again:\n"
                 + "\n".join(f"- {x}" for x in left))
    if left:
        sys.exit("deleted, but these are left:\n" + "\n".join(f"- {x}" for x in left))
    print("deleted; nothing of it is left on this computer")
