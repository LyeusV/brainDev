"""brain notify [status] | after <minutes> | test | send (internal: the background part)"""

import sys
import uuid
from pathlib import Path

from core import features, settings
from devices import connect
from notify import hook, sender


def run(brain: Path, action: str, value: str | None) -> int:
    if action == "send":
        sender.send(brain)
        return 0
    if not features.isOn(brain, "notify"):
        print("notifications are off: brain feature on notify")
        return 1
    conn = connect.read(brain)
    if action == "after":
        try:
            n = float((value or "").replace(",", "."))
            if not 0 <= n <= 1440:
                raise ValueError
        except ValueError:
            print("error: brain notify after <minutes>, e.g. 2", file=sys.stderr)
            return 1
        settings.put(brain, "notify", {"minutes": int(n) if n == int(n) else n})
    elif action == "test":
        if not conn:
            print("not connected: brain connect <https address of your brain's page>")
            return 1
        try:
            connect.ask(conn, "event", {"id": str(uuid.uuid4()), "kind": "done", "title": f"test · {conn['name']}", "text": ""})
        except connect.LinkError as e:
            print(f"error: {connect.why(e, conn)}")
            return 1
        print("sent: the devices with notifications on show it in a moment")
        return 0
    print(f"notifications: on; an agent's work counts from {hook.minutes(brain):g} min (brain notify after <minutes>); this computer is "
          + (f"connected to {conn['url']}, {len(sender.waiting(brain))} waiting" if conn else "not connected (brain connect <address>)"))
    return 0
