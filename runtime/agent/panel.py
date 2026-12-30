"""The Agent screen of the web page (server mode): the sessions of the user's computers, what happens in them, orders for them. An order is
signed on the device (web/src/features/agent/order.ts); this side only carries it (hub.py) and writes into the log of the devices that
there was one, without its text."""

import hashlib
import json
import re
import time
import zlib
from urllib.parse import quote

from agent import hub, orders, ready, reset, sessions
from agent.journal import ID
from core import fsUtil
from devices import p256, store
from devices import panel as devices
from web.panels.base import PanelError

NAME = "agent"
NAMES = {"claude": "Claude", "codex": "Codex", "agy": "Antigravity"}
WAIT, STEP = 25, 5
PART = 400_000  # bytes of entries in one answer
KINDS = ("send", "unsend", "answer", "stop", "look", "open", "forget", "again", "now", "goOn", "name", "routine", "routineOff", "routineNow")
LOGGED = {"send": "agentWork", "again": "agentWork", "answer": "agentAnswer", "open": "agentOpen", "routine": "agentRoutine", "routineNow": "agentWork"}
DANGER = ("bypassPermissions", "full-access", "skip")


def data(st, query: dict) -> dict:
    """?device= (this one) &rev= (what the page has) &session= &after= (the last number it has) &wait=1: answers when there is something
    new, at the latest after WAIT seconds."""
    h, session, device = hub.of(st.brain), query.get("session"), query.get("device") or ""
    if session and not ID.fullmatch(session):
        raise PanelError(400, "badInput")
    try:
        after = max(0, int(query.get("after") or 0))
    except ValueError:
        raise PanelError(400, "badInput") from None
    end = time.monotonic() + (WAIT if query.get("wait") else 0)
    with hub.CHANGED:
        turn = h.turns.get(device, 0)
        while True:
            there = bool(session) and h.owner(session) is not None
            if there and query.get("wait") and device and h.turns.get(device, 0) == turn:
                h.watching.setdefault(session, {})[device] = time.monotonic()
            approved = store.read(st.brain)["machines"]
            known = "".join(f"{i}{a.get('name')}{device in a.get('approved', [])}" for i, a in approved.items())
            last, rev = h.log(session).last if there else 0, f"{h.rev()}.{zlib.crc32(known.encode()):x}"
            left = end - time.monotonic()
            if rev != query.get("rev") or last > after or left <= 0 or h.turns.get(device, 0) != turn:
                break
            hub.CHANGED.wait(min(left, STEP))
        out = {"rev": rev, "last": last}
        if there and last > after:
            out["entries"] = h.log(session).read(after, PART)
        if not query.get("rev"):
            out["ready"], out["goOn"] = ready.all_(st.brain), reset.isOn(st.brain)
        if rev != query.get("rev"):
            out["machines"] = [one(h, i, m, approved, device) for i, m in h.machines.items() if i in approved]
    return out


def one(h: hub.Hub, ident: str, m: dict, approved: dict, device: str) -> dict:
    a = approved[ident]
    return {"id": ident, "name": a.get("name", "?"), "os": a.get("os", ""), "seen": a.get("seen", 0), "online": h.online(ident), "approved": device in a.get("approved", []),
            "since": m.get("since", ""), "folders": m["folders"], "agents": m["agents"], "sessions": [{"id": i, **s} for i, s in m["sessions"].items()], "routines": m.get("routines") or [],
            "orders": [{k: o.get(k) for k in ("id", "kind", "session", "text", "with", "at", "given", "refused", "new", "mode", "order", "ask", "say")} | whole(o) for o in m["orders"]]}


def withs(given) -> list[dict]:
    """The files of a message for the page."""
    return [{"name": devices.text(f.get("name"), 200), "sha": devices.text(f.get("sha"), 64)} for f in (given if isinstance(given, list) else [])[:50] if isinstance(f, dict)]


def whole(o: dict) -> dict:
    """A refused message goes back into the text box: all of it."""
    if "refused" not in o:
        return {}
    said = json.loads(o["order"])
    return {"text": str(said.get("text") or ""), "files": said.get("files") or []}


def order(st, body: dict) -> dict:
    """{device, order, sig}: into the line for its computer."""
    text, device, sig = body.get("order"), body.get("device"), body.get("sig")
    try:
        o = fsUtil.wellFormed(json.loads(text)) if isinstance(text, str) and len(text) < 900_000 else None
    except (ValueError, RecursionError):
        o = None
    if not isinstance(o, dict) or o.get("kind") not in KINDS or not isinstance(o.get("id"), str) or not ID.fullmatch(o["id"]) or not isinstance(o.get("machine"), str) \
            or not isinstance(device, str) or not isinstance(sig, str) or not isinstance(o.get("session", ""), str):
        raise PanelError(400, "badInput")
    known = store.read(st.brain)
    machine, d = known["machines"].get(o["machine"]), known["devices"].get(device)
    if not machine or not d:
        raise PanelError(404, "notFound")
    if device not in machine.get("approved", []) or not p256.verify(d["pub"], f"brain-agent|{text}".encode(), sig):
        raise PanelError(403, "notApproved")
    h = hub.of(st.brain)
    with hub.CHANGED:
        m = h.machines.get(o["machine"])
        if m is None:
            raise PanelError(404, "notFound")
        if any(x["id"] == o["id"] for x in m["orders"]):
            return {"ok": True}  # sent again, its answer was lost
        if o["id"] in h.dropped:
            return {"ok": True}  # taken back while it was on its way
        if len(m["orders"]) >= hub.WAITING:
            raise PanelError(429, "busy")
        if o.get("session") and (h.owner(o["session"]) not in (None, o["machine"]) or any(x["session"] == o["session"] for i, y in h.machines.items() if i != o["machine"] for x in y["orders"])):
            raise PanelError(409, "noSession")  # it belongs to another computer
        if o["kind"] == "answer" and any(x["kind"] == "answer" and x.get("ask") == o.get("ask") for x in m["orders"]):
            raise PanelError(409, "answered")
        new = o.get("new") if isinstance(o.get("new"), dict) else None
        m["orders"].append({"id": o["id"], "device": device, "order": text, "sig": sig, "at": int(time.time()), "kind": o["kind"], "session": o.get("session", ""),
                            "text": str(o.get("text") or "")[:300], "new": {k: str(new.get(k))[:500] for k in ("agent", "cwd")} if new else None,
                            "mode": str(o.get("mode") or "")[:40], "given": False, "with": withs(o.get("files")),
                            **({"ask": str(o.get("ask"))[:40], "say": str(o.get("option") or "")[:80]} if o["kind"] == "answer" else {})})
        try:
            h.save(o["machine"])
        except OSError:
            m["orders"].pop()  # the page sends it again
            raise
        h.changed()
    if o["kind"] in LOGGED:
        store.log(st.brain, "agentSkip" if o.get("mode") in DANGER else LOGGED[o["kind"]], d["name"], machine=machine.get("name", ""))
    return {"ok": True}


def drop(st, body: dict) -> dict:
    """{id, device, sig}: takes an order back that the computer has not got, or away one it refused. Signed like an order: by a device that is
    approved there, or by the one that gave it."""
    h, known, device, sig = hub.of(st.brain), store.read(st.brain), body.get("device"), body.get("sig")
    d = known["devices"].get(device) if isinstance(device, str) else None
    with hub.CHANGED:
        for ident, m in h.machines.items():
            for o in m["orders"]:
                if o["id"] == body.get("id"):
                    if not d or not isinstance(sig, str) or device != o["device"] and device not in known["machines"].get(ident, {}).get("approved", []) \
                            or not p256.verify(d["pub"], f"brain-drop|{o['id']}".encode(), sig):
                        raise PanelError(403, "notApproved")
                    if o.get("given") and "refused" not in o and h.online(ident):  # given to one that is off now: it may never have got it
                        raise PanelError(409, "tooLate")
                    m["orders"].remove(o)
                    h.dropped.append(o["id"])
                    h.save(ident)
                    h.changed()
                    return {"ok": True}
        if isinstance(body.get("id"), str) and ID.fullmatch(body["id"]):
            if body["id"] in h.past:
                raise PanelError(409, "tooLate")
            h.dropped.append(body["id"])
    return {"ok": True}


def away(st, body: dict) -> dict:
    """The page of this device is hidden or shows something else: its questions end, and it wants notifications again."""
    h, device = hub.of(st.brain), body.get("device")
    if isinstance(device, str) and device in store.read(st.brain)["devices"]:
        with hub.CHANGED:
            h.turns[device] = h.turns.get(device, 0) + 1
            for seen in h.watching.values():
                seen.pop(device, None)
            hub.CHANGED.notify_all()
    return {"ok": True}


def look(st, body: dict) -> dict:
    """The answer to a `look`, when it is there."""
    with hub.CHANGED:
        return {"look": hub.of(st.brain).looks.get(body.get("id")) if isinstance(body.get("id"), str) else None}


def find(st, body: dict) -> dict:
    """{words}: the sessions in whose messages and answers (with the name) every word is, the newest first, each with a piece of the text."""
    said = body.get("words")
    words = sessions.plain(said[:200]).split() if isinstance(said, str) else []
    if len("".join(words)) < 2:
        return {"found": []}
    h, approved = hub.of(st.brain), store.read(st.brain)["machines"]
    with hub.CHANGED:
        there = sorted(((s.get("at") or 0, i, str(s.get("title") or "")) for m, x in h.machines.items() if m in approved for i, s in x["sessions"].items() if not s.get("routine")), reverse=True)
    out = []
    for _, ident, title in there:
        texts = hub.texts(h.dir / "logs" / f"{ident}.jsonl")  # not under CHANGED: the work goes on meanwhile
        plain = [sessions.plain(x) for x in texts]
        if all(w in sessions.plain(title) or any(w in x for x in plain) for w in words):
            n, at = next(((n, x.find(w)) for w in (" ".join(words), *sorted(words, key=len, reverse=True)) for n, x in reversed(list(enumerate(plain))) if w in x), (-1, 0))
            piece = " ".join(texts[n][max(0, at - 40):at + 120].split()) if n >= 0 else ""
            out.append({"id": ident, "piece": f"… {piece}" if at > 40 else piece})
            if len(out) == 50:
                break
    return {"found": out}


def upload(st, body: dict) -> dict:
    """?device= &sig= over "brain-file|<sha256>": only from a device that some computer approved."""
    raw, device = body["bytes"], body.get("device")
    sha, known = hashlib.sha256(raw).hexdigest(), store.read(st.brain)
    d = known["devices"].get(device)
    if not d or not any(device in m.get("approved", []) for m in known["machines"].values()) or not p256.verify(d["pub"], f"brain-file|{sha}".encode(), body.get("sig")):
        raise PanelError(403, "notApproved")
    hub.room(st.brain)
    path = hub.of(st.brain).dir / "files" / sha
    path.parent.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(path, raw)
    store.private(path)
    return {"sha": sha, "size": len(raw)}


PICTURES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"), (b"RIFF", "image/webp"))


def file(st, query: dict) -> tuple[bytes, str, dict]:
    """?sha=: a picture or PDF of a session, while the server has it (hub.FILE_DAYS). Known by its first bytes; nothing else is shown.
    &save=<name>: any file, only to be saved."""
    sha = query.get("sha") or ""
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise PanelError(400, "badInput")
    raw = (hub.of(st.brain).dir / "files" / sha).read_bytes()
    if name := devices.text(query.get("save"), 200):
        return raw, "application/octet-stream", {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name, safe='')}", "Content-Security-Policy": "default-src 'none'; sandbox"}
    if raw.startswith(b"%PDF-"):  # the browser's own viewer; it does not run in a sandbox
        return raw, "application/pdf", {"Cache-Control": "private, max-age=86400"}
    kind = next((k for start, k in PICTURES if raw.startswith(start) and (k != "image/webp" or raw[8:12] == b"WEBP")), "")
    if not kind:
        raise PanelError(404, "notFound")
    return raw, kind, {"Cache-Control": "private, max-age=86400", "Content-Security-Policy": "default-src 'none'; sandbox"}


PAGES = {"file": file}
ACTIONS = {"away": away, "order": order, "drop": drop, "look": look, "find": find, "upload": upload, "ready": ready.change, "goOnAtReset": reset.change}
READS = tuple(x for x in ACTIONS if x not in ("ready", "goOnAtReset"))  # nothing of these is written into the brain: also on a read-only page, and without the lock of the notes
assert orders.LIFE < hub.FILE_DAYS * 86400
