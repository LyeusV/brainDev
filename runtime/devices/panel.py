"""Settings > Devices on the web page (server mode): which devices open this page, which computers are connected, what
happened (store.py). A device is known by a key pair the browser made and never gives away (web/src/features/devices/): its id is
the hash of the public key, and it signs what it says.

An approval is the computer's, not the server's: `brain device add` there shows a code, the page sends only a proof made with
it, the computer checks that (codes.py). This side carries the proof there and shows the answer."""

import hashlib
import json
import re
import secrets
import threading
import time

from core import features
from devices import p256, store
from web.panels.base import PanelError

NAME = "devices"
ALIVE = 45  # seconds since a computer asked: `brain device add` is still open there
TRIES: dict = {}  # attempt id -> {machine, device, proof, at, state}; memory only
RUNS: dict = {}  # computer -> which `brain device add` is open there
WAITS = 60  # seconds a proof waits for the computer
CHANGED = threading.Condition()
MANY = 100  # devices no computer approved: beyond that the one not seen for the longest goes
REVOKED = 2000  # kept for a computer, of those it never said it approved; the ones it did approve are always kept until it knows
OPEN_AGAIN = 12 * 3600  # one line in the log for each half day a device is used


def idOf(pub: str) -> str:
    return p256.b64(hashlib.sha256(p256.unb64(pub)).digest()[:16])


def asked(t: dict) -> bool:
    return t["state"] == "asked" and time.time() - t["at"] < WAITS


def text(value, limit: int = 80) -> str:
    return re.sub(r"\s+", " ", "".join(c for c in value if c.isprintable()))[:limit].strip() if isinstance(value, str) else ""


def hello(st, body: dict) -> dict:
    """The page was opened on a device. sig: over "brain-hello|<csrf token>|<lang>|<name>"; the token is the one of this session, so
    nobody sends another device's hello again."""
    from web import caller  # noqa: PLC0415
    pub, sig, c = body.get("pub"), body.get("sig"), caller.now()
    if not isinstance(pub, str) or not c["csrf"] or not p256.verify(pub, f"brain-hello|{c['csrf']}|{body.get('lang')}|{body.get('name')}".encode(), sig):
        raise PanelError(400, "badInput")
    ident, now = idOf(pub), int(time.time())
    with store.edit(st.brain) as data:
        for old in [k for k, d in data["devices"].items() if now - d.get("seen", 0) > store.FORGET_DAYS * 86400]:
            forget(data, old)
        if ident not in data["devices"]:
            mine = {x for m in data["machines"].values() for x in m.get("approved", [])}
            loose = sorted((k for k in data["devices"] if k not in mine), key=lambda k: (bool(data["devices"][k].get("push")), data["devices"][k].get("seen", 0)))
            for old in loose[:max(0, len(loose) - MANY + 1)]:
                del data["devices"][old]
        d = data["devices"].get(ident)
        new, before = d is None, dict(d or {})
        first = new and not data["devices"]
        d = data["devices"].setdefault(ident, {"pub": pub, "first": now, "detail": True})
        d.update({"name": text(body.get("name")) or "?", "lang": "tr" if body.get("lang") == "tr" else "en", "seen": now, "ip": c["ip"], "country": c["country"]})
    if new:
        store.log(st.brain, "newDevice", d["name"])
        if not first:
            features.call(st.brain, "notify", "tell", "device", d["name"], place(c), skip=ident)
    elif now - before.get("logged", before.get("seen", 0)) > OPEN_AGAIN or before.get("country") != c["country"]:
        store.log(st.brain, "open", d["name"])
    return {"id": ident, "new": new}


def place(c: dict) -> str:
    return " · ".join(x for x in (c["country"], c["ip"]) if x)


def forget(data: dict, ident: str) -> None:
    data["devices"].pop(ident, None)
    for m in data["machines"].values():  # all of them: one may have approved it and not have said so yet
        was, gone = ident in m.get("approved", []), m.setdefault("revoked", [])
        m["approved"] = [x for x in m.get("approved", []) if x != ident]
        if ident not in gone and (was or len(gone) < REVOKED):  # nobody pushes one out of this list by removing many others
            gone.append(ident)


def data(st, query: dict) -> dict:
    now, d = time.time(), store.read(st.brain)
    if query.get("attempt"):
        t = TRIES.get(query["attempt"])
        return {"state": "gone" if not t or t["state"] == "asked" and not asked(t) else t["state"]}
    return {
        "devices": sorted(({"id": k, **{x: v.get(x) for x in ("name", "first", "seen", "ip", "country", "detail")}, "push": bool(v.get("push")),
                            "approved": [m for m, x in d["machines"].items() if k in x.get("approved", [])]} for k, v in d["devices"].items()),
                          key=lambda x: -(x["seen"] or 0)),
        "machines": [{"id": k, "name": m.get("name", "?"), "os": m.get("os", ""), "seen": m.get("seen"), "asks": m.get("codesUntil", 0) > now,
                      "lockedUntil": m.get("lockedUntil", 0)} for k, m in d["machines"].items()],
        "log": store.logged(st.brain)[:500], "logDays": store.LOG_DAYS, "unusedDays": store.UNUSED_DAYS}


def approve(st, body: dict) -> dict:
    """A code was typed on the device: {machine, device, proof, nonce}. The answer comes from the computer: ask data(attempt)."""
    d, ident, where = store.read(st.brain), body.get("device"), body.get("machine")
    machine = d["machines"].get(where) if isinstance(where, str) else None
    device = d["devices"].get(ident) if isinstance(ident, str) else None
    if not machine or not device or not isinstance(body.get("proof"), str) or not re.fullmatch(r"[0-9a-f]{64}", body["proof"]) \
            or not isinstance(body.get("nonce"), str) or not re.fullmatch(r"[0-9a-f]{32}", body["nonce"]):
        raise PanelError(400, "badInput")
    if machine.get("codesUntil", 0) < time.time():
        raise PanelError(409, "noCodeThere")
    attempt = secrets.token_hex(8)
    with CHANGED:
        for old in [k for k, t in TRIES.items() if time.time() - t["at"] > 900]:
            del TRIES[old]
        if sum(asked(t) and t["machine"] == where for t in TRIES.values()) >= 5:
            raise PanelError(429, "busy")
        TRIES[attempt] = {"machine": where, "device": ident, "pub": device["pub"], "name": device["name"], "proof": body["proof"],
                          "nonce": body["nonce"], "run": RUNS.get(where, ""),
                          "at": time.time(), "state": "asked"}
        CHANGED.notify_all()
    return {"attempt": attempt}


def remove(st, body: dict) -> dict:
    """The device is gone from here: no push, and every computer that approved it hears it at its next contact."""
    with store.edit(st.brain) as d:
        gone = d["devices"].get(body.get("id")) if isinstance(body.get("id"), str) else None
        if not gone:
            raise PanelError(404, "notFound")
        forget(d, body["id"])
    store.log(st.brain, "removed", gone["name"])
    return data(st, {})


def removeMachine(st, body: dict) -> dict:
    with store.edit(st.brain) as d:
        gone = d["machines"].pop(body.get("id"), None) if isinstance(body.get("id"), str) else None
        if gone:  # when it comes back: what it had approved needs a new code
            d["gone"] = dict([*d["gone"].items(), (body["id"], [*gone.get("revoked", []), *gone.get("approved", [])])][-50:])
    if not gone:
        raise PanelError(404, "notFound")
    store.log(st.brain, "machineRemoved", gone.get("name", ""))
    return data(st, {})


ACTIONS = {"hello": hello, "approve": approve, "remove": remove, "removeMachine": removeMachine}
READS = tuple(ACTIONS)  # nothing of it is written into the brain: also on a read-only page, and without the lock of the notes
