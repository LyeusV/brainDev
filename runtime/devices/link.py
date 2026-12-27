"""Where a computer of the user reaches the server: POST /api/link/<action>, only with a Cloudflare service token whose id is in
BRAIN_WEB_SERVICES (web/access.py). That token opens nothing else: no page, no note. Each request names the computer:
{machine (its id), name, os}. The other end is devices/connect.py."""

import re
import time
from collections import defaultdict, deque

from core import features
from devices import panel, store
from web import caller
from web.panels.base import PanelError

WAIT = 25  # seconds an answer may wait for news; Cloudflare gives up after about 100
KINDS = ("done", "asks", "failed", "test")
A_MINUTE = 30  # notices of one computer; more: it sends them later
LOCK_MAX = 3600
_told: dict = defaultdict(deque)


def known(st, body: dict) -> tuple[str, str]:
    """The computer, written down with the time; a new one goes into the log and to the devices."""
    ident, name = body.get("machine"), panel.text(body.get("name"), 40) or "?"
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{16}", ident):
        raise PanelError(400, "badInput")
    service, now = caller.now()["service"], int(time.time())
    with store.edit(st.brain) as data:
        m = data["machines"].get(ident)
        if m and m.get("service") != service:
            raise PanelError(403, "otherService")  # the id of a computer that came with another token
        new = m is None
        if new and len(data["machines"]) >= 50:
            raise PanelError(429, "busy")
        m = data["machines"].setdefault(ident, {"approved": [], "revoked": data["gone"].pop(ident, [])})
        if now - m.get("seen", 0) > 20 or m.get("name") != name:
            m.update({"name": name, "os": panel.text(body.get("os"), 20), "seen": now, "service": service})
    if new:
        store.log(st.brain, "newMachine", name)
        features.call(st.brain, "notify", "tell", "machine", name, panel.place(caller.now()))
    return ident, name


def hello(st, body: dict) -> dict:
    """approved: the devices the computer knows, so the page shows its list and no other. The answer names those the user took away."""
    ident, _ = known(st, body)
    approved = [x for x in body.get("approved", []) if isinstance(x, str)][:200] if isinstance(body.get("approved"), list) else None
    with store.edit(st.brain) as data:
        m = data["machines"][ident]
        # Taken away on the page, or not known here any more (this server lost its data): approved again with a code.
        gone = [x for x in m.get("revoked", []) if approved is None or x in approved]
        gone += [x for x in approved or [] if x not in data["devices"] and x not in gone]
        if approved is not None:
            m["revoked"] = gone
            m["approved"] = [x for x in approved if x not in gone and x in data["devices"]]
    return {"ok": True, "revoked": gone, "brain": st.brain.name}


def codes(st, body: dict) -> dict:
    """`brain device add` is open there (run: this one of them): wait for a device that sends a proof. What was typed for an earlier
    one is not judged by this one."""
    ident, _ = known(st, body)
    run = panel.text(body.get("run"), 40)
    with panel.CHANGED:
        if not body.get("new") and panel.RUNS.get(ident, run) != run:  # opened again in another terminal: that one counts
            raise PanelError(409, "replaced")
    with store.edit(st.brain) as data:
        data["machines"][ident]["codesUntil"] = time.time() + panel.ALIVE if body.get("open", True) else 0
        if body.get("open", True):
            data["machines"][ident].pop("lockedUntil", None)
    with panel.CHANGED:
        for t in panel.TRIES.values():
            if t["machine"] == ident and t["state"] == "asked" and (t["run"] != run or not body.get("open", True)):
                t["state"] = "gone"
        panel.RUNS[ident] = run
        panel.CHANGED.notify_all()
    end = time.monotonic() + (WAIT if body.get("open", True) else 0)
    with panel.CHANGED:
        while True:
            if panel.RUNS.get(ident) != run:
                raise PanelError(409, "replaced")
            found = [{"attempt": k, **{x: t[x] for x in ("device", "pub", "name", "proof", "nonce")}} for k, t in panel.TRIES.items()
                     if t["machine"] == ident and t["run"] == run and panel.asked(t)]
            left = end - time.monotonic()
            if found or left <= 0:
                return {"attempts": found}
            panel.CHANGED.wait(left)


def verdict(st, body: dict) -> dict:
    """What the computer says about a proof: ok, wrong or locked."""
    ident, name = known(st, body)
    state = body.get("state")
    t = panel.TRIES.get(body.get("attempt")) if isinstance(body.get("attempt"), str) else None
    if not t or t["machine"] != ident or state not in ("ok", "wrong", "locked"):
        raise PanelError(400, "badInput")
    with panel.CHANGED:
        if t["state"] == state:
            return {"ok": True}  # sent again, its answer was lost
        if t["state"] != "asked":
            raise PanelError(409, "gone")
        t["state"] = state
    with store.edit(st.brain) as data:
        m = data["machines"][ident]
        if state == "ok":
            m["approved"] = [*(x for x in m.get("approved", []) if x != t["device"]), t["device"]]
            m["revoked"] = [x for x in m.get("revoked", []) if x != t["device"]]
        if state != "wrong":
            m["codesUntil"] = 0
        if state == "locked" and isinstance(body.get("until"), int):
            m["lockedUntil"] = min(body["until"], int(time.time()) + LOCK_MAX)
    store.log(st.brain, {"ok": "approved", "wrong": "wrongCode", "locked": "locked"}[state], t["name"], machine=name)
    features.call(st.brain, "notify", "tell", {"ok": "approved", "wrong": "code", "locked": "code"}[state], t["name"], name,
                  skip=t["device"] if state == "ok" else "")
    return {"ok": True}


def event(st, body: dict) -> dict:
    """Something happened there that the user wants to hear (notify/hook.py). id: sent again, it is told once."""
    machine, name = known(st, body)
    kind, ident = body.get("kind"), body.get("id")
    if kind not in KINDS or not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f-]{8,64}", ident):
        raise PanelError(400, "badInput")
    times, now = _told[machine], time.monotonic()
    while times and now - times[0] > 60:
        times.popleft()
    if len(times) >= A_MINUTE:
        raise PanelError(429, "busy")
    times.append(now)
    out = features.call(st.brain, "notify", "tell", kind, panel.text(body.get("title"), 120), panel.text(body.get("text"), 300),
                        machine=name, op=ident, at=body.get("at") if isinstance(body.get("at"), int) else None)
    if out is None:
        raise PanelError(404, "notFound")
    return {"ok": True}


def heard(action):
    """Every answer names the devices the user took away: the computer drops them at its next contact, whatever that is."""
    def run(st, body: dict) -> dict:
        out = action(st, body)
        return {"revoked": store.read(st.brain)["machines"].get(body["machine"], {}).get("revoked", []), **out}
    return run


ACTIONS = {"hello": hello, "codes": heard(codes), "verdict": heard(verdict), "event": heard(event)}
