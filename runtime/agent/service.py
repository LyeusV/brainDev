"""The connector as a background program of this user: at logon and kept alive like the sync service (host/), but one of its own, so
agents work without sync too. Never as root."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import host
from agent import journal
from core import fsUtil, lock, paths

SAFETY_HOURS = 1
STOP, LOCK, INFO = "stop", "run.lock", "service.json"
ABOUT = "brain agents from the web page (brain feature off agent removes it)"


def name(brain: Path) -> str:
    return f"brainAgent-{journal.home(brain).name}"


def args(brain: Path, what: str) -> list[str]:
    return ["-I", str(Path(brain) / paths.RUNTIME_DIR / "brain.py"), "agent", what, "--brain", str(brain)]


def allowed() -> bool:
    return not (os.environ.get("BRAIN_NO_SERVICE") or os.environ.get("BRAIN_NO_BACKGROUND"))


def isRoot() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def refuse() -> str:
    return ("not as root: agents that take work from a phone run as a normal user, best one of its own (README, agents)" if isRoot() else "")


def sudoNote() -> str:
    """A user whose sudo asks for no password is nearly root."""
    if sys.platform == "win32" or not shutil.which("sudo"):
        return ""
    try:
        free = subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        free = False
    return ("WARNING: sudo asks this user for no password, so an agent here can change the whole computer. Better: a second user without sudo "
            "(README, agents), or take NOPASSWD out of the sudoers file.") if free else ""


def running(brain: Path) -> bool:
    """The connector holds this lock as long as it lives."""
    path = journal.home(brain) / LOCK
    if not path.exists():
        return False
    try:
        with lock.heldPath(path, 0):
            return False
    except lock.Busy:
        return True


def install(brain: Path) -> None:
    host.installService(name(brain), args(brain, "run"), args(brain, "ensure"), SAFETY_HOURS, journal.home(brain), ABOUT)


def ensure(brain: Path) -> str:
    from core import features  # noqa: PLC0415
    if not allowed() or refuse() or not features.isOn(brain, "agent"):
        return "off"
    if running(brain):
        return "running"
    host.startService(name(brain), args(brain, "run"))
    return "started"


def stop(brain: Path, wait: float = 30) -> bool:
    file = journal.home(brain) / STOP
    if not running(brain):
        return True
    fsUtil.atomicWrite(file, "")
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not running(brain):
            return True
        time.sleep(0.3)
    return False


def on(brain: Path) -> list[str]:
    if not allowed() or refuse():
        return []
    install(brain)
    if not host.MANAGED:
        ensure(brain)
    return []


def off(brain: Path) -> list[str]:
    """Nothing of it stays on this computer; the agents keep their own sessions."""
    if allowed():
        host.removeService(name(brain))
        if not stop(brain):
            return [str(journal.home(brain))]  # tried again later
    if journal.home(brain).exists():
        from agent import agy  # noqa: PLC0415
        from devices import connect  # noqa: PLC0415
        agy.clear()
        if conn := connect.read(brain):
            try:
                connect.ask(conn, "agentOff", {}, 15)
            except connect.LinkError:
                pass  # it sees that this computer is quiet and forgets it after a while
        shutil.rmtree(journal.home(brain), **fsUtil.RMTREE_READONLY)
    return []


def status(brain: Path) -> int:
    from agent import connector, folders  # noqa: PLC0415
    from core import features  # noqa: PLC0415
    from devices import codes, connect  # noqa: PLC0415
    if not features.isOn(brain, "agent"):
        print("off on this computer: brain feature on agent")
        return 1
    conn, info = connect.read(brain), journal.load(journal.home(brain) / INFO, {})
    print(f"connector: {'running' if running(brain) else 'NOT running: brain agent ensure'}")
    print(f"page: {conn['url'] if conn else 'not connected: brain connect <address of your page>'}" + (f" ({info['error']})" if info.get("error") else ""))
    print(f"approved devices: {', '.join(d['name'] for d in codes.approved(brain).values()) or 'none: brain device add'}")
    print("agents: " + (", ".join(connector.installed()) or "none found (claude, codex, agy)"))
    print("folders:\n  " + "\n  ".join(f["path"] for f in folders.all(brain)))
    if note := sudoNote():
        print(note)
    return 0


def run(brain: Path, action: str, values: list[str]) -> int:
    from core import features  # noqa: PLC0415
    if action == "status":
        return status(brain)
    if action == "folder":
        from agent import folders  # noqa: PLC0415
        if not values:
            print("\n".join(f["path"] for f in folders.all(brain)))
            return 0
        if len(values) != 2 or values[0] not in ("add", "remove"):
            print("usage: brain agent folder [add|remove <path>]")
            return 1
        return folders.change(brain, *values)
    if not features.isOn(brain, "agent"):
        print("off on this computer: brain feature on agent")
        return 0
    if why := refuse():
        print(f"error: {why}", file=sys.stderr)
        return 1
    if action == "ensure":
        print(ensure(brain))
        return 0
    from agent import connector  # noqa: PLC0415
    return connector.main(brain)
