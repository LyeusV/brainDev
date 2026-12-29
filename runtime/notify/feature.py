"""Notifications: a phone or a computer hears that an agent finished, waits for an answer, that a new device came, that a wrong
code was typed; also when the page is closed (Web Push). On the server: panel.py (which device wants them), push.py (sends),
plans.py (what the plan reminds of).
On the computer where the agent runs: hook.py (when), sender.py (carries it to the server)."""

from pathlib import Path

SCOPE = "brain"
NEXT = ("Next: on each computer `brain connect <address of your page>` (README, notifications), then on the phone Settings > Notifications.\n"
        "Agents that are open now: start them again, so they have the new hook.")
PANELS = {"devices": "devices.panel", "notify": "notify.panel"}
# clients/agents.py: agent -> {hook event: matcher}, the hook hooks/asks.py. Antigravity has no such event.
HOOKS = {"claude": {"Notification": "permission_prompt|elicitation_dialog|elicitation_url_dialog|agent_needs_input"}, "codex": {"PermissionRequest": ""}}


def tell(brain: Path, kind: str, title: str, text: str = "", **more) -> bool:
    from notify import push  # noqa: PLC0415
    return push.tell(brain, kind, title, text, **more)


def minute(brain: Path) -> None:
    from notify import plans  # noqa: PLC0415
    plans.look(brain)


def turnBegin(brain: Path, agent: str, data: dict) -> None:
    from notify import hook  # noqa: PLC0415
    hook.begin(brain, agent, data)


def turnEnd(brain: Path, agent: str, data: dict) -> None:
    from notify import hook  # noqa: PLC0415
    hook.end(brain, agent, data)


def asks(brain: Path, agent: str, data: dict) -> None:
    from notify import hook  # noqa: PLC0415
    hook.asks(brain, agent, data)


def sendLeft(brain: Path) -> None:
    from notify import sender  # noqa: PLC0415
    sender.start(brain, onlyIfWaiting=True)


def switched(brain: Path, on: bool) -> list[str]:
    """The agents' hook files with or without the Notification event, here and in linked projects."""
    from clients import agents, link  # noqa: PLC0415
    left = []
    try:
        link.ownFiles(brain)
        if agents.unreadable(brain):
            left.append(str(brain))
    except OSError:
        left.append(str(brain))
    left += link.followFeatures(brain)
    if not on:
        from notify import sender  # noqa: PLC0415
        sender.clear(brain)
    return left
