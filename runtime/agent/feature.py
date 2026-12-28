"""Agents from the phone: Claude Code, Codex and Antigravity of the user's own computers, driven from the web page.

On each computer a small program (connector.py) calls the server, takes the work that an approved device signed (devices/codes.py),
runs the user's own, unchanged agent command there (claude.py, codex.py, agy.py) and writes what happens into a numbered journal
(journal.py). The server (link.py, panel.py) only carries: it keeps the waiting messages and a copy of the journals, and can start
nothing by itself."""

import socket
from pathlib import Path

SCOPE = "machine"
HELP = "give this computer's agents work from the web page on your phone (Claude Code, Codex, Antigravity)"
NEXT = ("Next: `brain connect <address of your page>` if this computer is not connected yet, then `brain device add` and type the code on the phone "
        "(Settings > Devices).\nFolders: this brain and its linked projects; others: `brain agent folder add <path>`. State: `brain agent status`.")
PANELS = {"devices": "devices.panel", "agent": "agent.panel"}
LINKS = "agent.link"  # what a connected computer may ask (devices/link.py)
KEY = "agentMachines"  # settings.json: {computer: true}, so the server knows that there is one and shows the screen


def elsewhere(brain: Path) -> bool:
    """On at some computer of this brain: the page of the server has the screen."""
    from core import settings  # noqa: PLC0415
    found = settings.read(brain).get(KEY)
    return isinstance(found, dict) and any(v is True for v in found.values())


def unused(brain: Path) -> None:
    """The server: off at every computer."""
    from devices import store  # noqa: PLC0415
    if (store.folder(brain) / "agent").exists():
        from agent import hub  # noqa: PLC0415
        hub.clear(brain)


def refuse(brain: Path) -> str:
    """Why it cannot be switched on here ("": it can)."""
    from agent import service  # noqa: PLC0415
    return service.refuse()


def switched(brain: Path, on: bool) -> list[str]:
    from agent import service  # noqa: PLC0415
    from core import settings  # noqa: PLC0415
    found = settings.read(brain).get(KEY)
    now = {k: v for k, v in (found if isinstance(found, dict) else {}).items() if v is True and k != socket.gethostname()}
    if on:
        now[socket.gethostname()] = True
    settings.put(brain, KEY, now or None)
    return service.on(brain) if on else service.off(brain)


def problems(brain: Path) -> list[str]:
    from agent import service  # noqa: PLC0415
    from devices import connect  # noqa: PLC0415
    out = [] if not service.allowed() or service.running(brain) else ["agents: the program that takes work from the web page does not run (brain agent ensure)"]
    if not connect.read(brain):
        out.append("agents: this computer is not connected to the web page (brain connect <address>)")
    return [*out, *filter(None, [service.sudoNote()])]


def note(brain: Path) -> str:
    """Printed after switching on."""
    from agent import service  # noqa: PLC0415
    from core import features  # noqa: PLC0415
    lines = [service.sudoNote()]
    if not features.isOn(brain, "notify"):
        lines.append("Notifications are off, so nothing tells you when work is done: `brain feature on notify`.")
    return "\n".join(x for x in lines if x)
