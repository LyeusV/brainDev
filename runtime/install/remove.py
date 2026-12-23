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
from pathlib import Path

from capture import hotkey, listener
from clients import link as links
from core import fsUtil, paths
from install import pathSetup, update
from search import index
from sync import service, sync
from undo.store import gone

KEYED = ("search", "undo", "web")  # DATA_DIR/<name>/<brain key>/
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


def otherBrains(brain: Path) -> bool:
    """Another brain keeps something in the data folder."""
    key, backups = index.brainKey(brain), update.backupDir(brain).name
    names = {name: {p.name for p in (paths.DATA_DIR / name).glob("*") if KEY.match(p.name) and not (name == "undo" and gone(p))}
             - {key} for name in KEYED}
    names["backups"] = {p.name for p in update.BACKUPS.glob("*")} - {backups}
    if any(names.values()) or len(links.loadLinks()) > len(links.linksOf(brain)):
        return True
    return (paths.DATA_DIR / hotkey.SETTINGS).is_file() and not hotkeyOurs(brain) if sys.platform == "win32" else False


def dataPaths(brain: Path) -> list[Path]:
    """What goes from the data folder: all of it, or this brain's part when another brain uses it."""
    root = paths.DATA_DIR
    if not root.is_dir():
        return []
    if not otherBrains(brain):
        return [root]
    key = index.brainKey(brain)
    found = [*(root / name / key for name in KEYED), root / "links" / f"{key}.json", update.backupDir(brain),
             *(root / "locks").glob(f"{key}-*")]
    return [p for p in found if p.exists()]


def plan(brain: Path) -> list[str]:
    out = [f"unlink project {p}" for p in links.linksOf(brain)]
    if hotkeyOurs(brain):
        out.append("switch Ctrl+Alt+B off (listener and start-up shortcut)")
    if (brain / ".git").is_dir():
        out.append("remove the background sync service")
    out.append("take the brain command off the PATH, stop the web page")
    out += [f"delete {p}" + (" (backups, search index, undo)" if p == paths.DATA_DIR else "") for p in dataPaths(brain)]
    return out + [f"delete {brain} with all its notes"]


def drop(path: Path) -> None:
    """Delete a file or a folder tree; a program that still holds a file gets a few seconds to let go."""
    for attempt in range(5):
        try:
            if path.is_dir() and not fsUtil.isLink(path):
                shutil.rmtree(fsUtil.longPath(path), **fsUtil.RMTREE_READONLY)
            elif path.exists():
                path.unlink()
            return
        except OSError:
            if attempt == 4:
                raise
            time.sleep(1)


def delete(brain: Path) -> list[str]:
    """Do it; returns what could not be removed (empty: nothing is left). A project that cannot be unlinked: only that is
    returned and the brain is still whole."""
    left = []

    def step(what: str, fn) -> None:
        try:
            fn()
        except (Exception, SystemExit) as e:  # one part that fails must not keep the others
            left.append(f"{what}: {e}")

    from web import control  # noqa: PLC0415
    data = dataPaths(brain)  # before anything goes: unlink and hotkey off change what it sees
    for project in list(links.linksOf(brain)):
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
    step("web page", lambda: control.stop(brain))
    step("PATH", lambda: pathSetup.run("off", brain / paths.RUNTIME_DIR))
    os.chdir(brain.parent)
    for path in [*data, brain]:
        step(f"delete {path}", lambda p=path: drop(p))
    if brain.is_dir() and not any(brain.iterdir()):
        left[:] = [x for x in left if not x.startswith(f"delete {brain}:")]
        left.append(f"{brain} is empty but open in a terminal: leave the folder there, then delete it")
    return left


def run(brain: Path) -> None:
    if brain == paths.ROOT and not paths.DEPLOYED or brain in Path.home().parents or brain in (Path.home(), Path(brain.anchor)):
        sys.exit(f"error: {brain} is not a folder to delete.")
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
