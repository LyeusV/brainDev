"""The computers' side of the server (devices/link.py lets them in): orders go there, news come back (connector.py is the other end)."""

import base64
import hashlib
import os
import re
import time

from agent import hub
from agent.journal import ID
from agent.panel import NAMES, withs
from core import features, fsUtil
from devices import panel as devices
from devices import store
from devices.link import WAIT, heard, known
from web.panels.base import PanelError

SESSION = ("agent", "cwd", "title", "model", "effort", "mode", "state", "error", "real", "realEffort", "named", "routine")
PART = 2_000_000  # characters of orders in one answer
WATCHED = 10  # seconds: a page that shows this session needs no notification


def agent(st, body: dict) -> dict:
    """{done: {order: "" or why not}}; the answer waits for orders."""
    machine, name = known(st, body)
    h, done = hub.of(st.brain), body.get("done")
    refused = []
    with hub.CHANGED:
        m, news = h.machine(machine), False
        h.open[machine] = h.open.get(machine, 0) + 1
        try:
            for o in list(m["orders"]):
                if not isinstance(done, dict) or o["id"] not in done:
                    continue
                news, why = True, devices.text(done[o["id"]], 40)
                if why and o["kind"] in ("send", "routine", "routineNow"):  # the page says so, until the user takes it away
                    o.update(refused=why, given=True)
                else:
                    m["orders"].remove(o)
                    h.past.append(o["id"])
                if why == "notApproved":
                    refused.append(o)
                if why and o["kind"] == "look":
                    h.looks[o["id"]] = {"error": why}
            if news or not (h.dir / f"{machine}.json").exists():
                h.save(machine)
                h.changed()
            end = time.monotonic() + WAIT
            while not (found := [o for o in m["orders"] if "refused" not in o]) and (left := end - time.monotonic()) > 0 and not refused:
                hub.CHANGED.wait(min(left, 5))
                if h.machines.get(machine) is not m:
                    break
            size = 0
            for n, o in enumerate(found):
                size += len(o["order"])
                if n and size > PART:  # the rest with the next answer
                    found = found[:n]
                    break
            if any(not o.get("given") for o in found):
                for o in found:
                    o["given"] = True
                h.save(machine)
                h.changed()
            out = {"server": h.id, "now": int(time.time()), "orders": [{k: o[k] for k in ("id", "device", "order", "sig")} for o in found]}
        finally:
            h.open[machine] -= 1
            h.heard[machine] = time.monotonic()
    for o in refused:
        store.log(st.brain, "agentRefused", store.read(st.brain)["devices"].get(o["device"], {}).get("name", "?"), machine=name)
    return out


def agentNews(st, body: dict) -> dict:
    """{sessions: [...], gone: [...], events: {session: {after, entries}}, looks, folders?, agents?, all?}. The answer: the last number of
    each journal here."""
    machine, name = known(st, body)
    h, tell, told = hub.of(st.brain), [], {}
    hub.room(st.brain)
    with hub.CHANGED:
        m, news = h.machine(machine), False
        h.heard[machine] = time.monotonic()
        given = {s["id"]: s for s in body.get("sessions") or [] if isinstance(s, dict) and isinstance(s.get("id"), str) and ID.fullmatch(s["id"])}
        for ident, s in given.items():
            if h.owner(ident) not in (None, machine):
                continue
            now = {**{k: devices.text(s.get(k), 500) for k in SESSION}, "made": number(s.get("made")), "at": number(s.get("at")),
                   "handed": [devices.text(x, 40) for x in (s.get("handed") if isinstance(s.get("handed"), list) else [])[:50]],
                   "queue": [{"id": q["id"], "text": devices.text(q.get("text"), 300), "files": number(q.get("files")), "with": withs(q.get("with")), "held": q.get("held") is True, "from": number(q.get("from")), "auto": q.get("auto") is True} for q in s.get("queue") or [] if isinstance(q, dict) and isinstance(q.get("id"), str)]}
            news, m["sessions"][ident] = news or m["sessions"].get(ident) != now, now
        gone = body.get("gone") if isinstance(body.get("gone"), list) else []
        for ident in [i for i in m["sessions"] if i in gone or body.get("all") is True and i not in given]:
            del m["sessions"][ident]
            h.dropSession(ident)
            news = True
        if (since := devices.text(body.get("since"), 40)) and m.get("since") != since:
            m["since"], news = since, True
        skipped = [r for r in body["routines"][:200] if isinstance(r, dict) and missed(r, m.get("routines") or [])] if isinstance(body.get("routines"), list) else []
        for key in ("folders", "agents", "routines"):
            if isinstance(body.get(key), list) and m.get(key) != body[key]:
                m[key], news = body[key], True
        for ident, e in (body.get("events") or {}).items() if isinstance(body.get("events"), dict) else ():
            if ident not in m["sessions"] or not isinstance(e, dict) or not isinstance(e.get("entries"), list):
                continue
            fresh = h.log(ident).add(number(e.get("after")), e["entries"])
            if fresh:
                m["sessions"][ident]["at"] = max(m["sessions"][ident]["at"] if "place" in fresh[-1] else 0, number(fresh[-1].get("at")))
                tell += [(ident, x) for x in fresh if x["t"] in ("ask", "end")]
        for ident, look in (body.get("looks") or {}).items() if isinstance(body.get("looks"), dict) else ():
            if isinstance(look, dict) and ID.fullmatch(ident):
                h.looks = dict([*h.looks.items(), (ident, look)][-50:])
        if news:
            h.save(machine)
        if body.get("all") is True:
            h.tidy()
        h.changed() if news else hub.CHANGED.notify_all()
        told = {i: h.log(i).last for i in m["sessions"]}
        notices = [notice(h, machine, i, x) for i, x in tell]
    for kind, title, text, skip, op, at in filter(None, notices):
        features.call(st.brain, "notify", "tell", kind, title, text, machine=name, skip=skip, op=op, at=at, to=f"agent/{op[6:42]}")
    for r in skipped:
        at = r["skipped"]["at"]
        features.call(st.brain, "notify", "tell", "missed", devices.text(r.get("name"), 80), machine=name, op=f"routine-{machine}-{r.get('key')}-{at}", to="routines")
    return {"last": told}


def missed(r: dict, known: list) -> bool:
    """Its computer was off at its time: the user hears it once, and not from days ago."""
    now = r.get("skipped") if isinstance(r.get("skipped"), dict) else {}
    return now.get("why") == "late" and time.time() - number(now.get("at")) < 86400 and now not in [x.get("skipped") for x in known if isinstance(x, dict) and x.get("key") == r.get("key")]


def number(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def notice(h: hub.Hub, machine: str, ident: str, x: dict) -> tuple | None:
    """What the user hears: done, failed, a question. Not from days ago, not to the device that shows it now."""
    s, at = h.machines[machine]["sessions"][ident], number(x.get("at"))
    if x["t"] == "end" and (x.get("how") not in ("done", "failed") or x.get("quiet") is True) or time.time() - at > 12 * 3600:
        return None
    if x["t"] == "ask":
        kind = "asks"
        text = x.get("title") or x.get("tool") or next((q.get("question", "") for q in x.get("questions") or [] if isinstance(q, dict)), "") or plain(x.get("text"))
    else:
        kind = "done" if x["how"] == "done" else "failed"
        last = [e for e in h.log(ident).read(max(0, x["n"] - 400), 1_000_000) if e["n"] < x["n"]]
        why = devices.text(x.get("error"), 300)
        text = ("" if re.fullmatch(r"[a-zA-Z]+", why) else why) if kind == "failed" else plain(next((e.get("add") for e in reversed(last) if e["t"] == "text"), ""))
    watching = {d: t for d, t in h.watching.get(ident, {}).items() if time.monotonic() - t < WATCHED}
    folder = re.split(r"[/\\]", s["cwd"].rstrip("/\\"))[-1]
    title = s["title"] if s.get("routine") else f"{NAMES.get(s['agent'], s['agent'])} · {folder}"
    if s.get("routine") and kind == "done":  # its answer from the beginning: it is told to begin with what matters
        said = [e for e in last if e["t"] == "text"]
        kind, text = "routine", plain("".join(e.get("add", "") for e in said if e.get("id") == said[-1].get("id"))) if said else ""
    return kind, title, devices.text(text, 300), max(watching, key=watching.get, default=""), f"agent-{ident}-{x['n']}", at


def plain(text) -> str:
    try:
        from notify import hook  # noqa: PLC0415
        return hook.plain(text)
    except ImportError:
        return devices.text(text, 300)


def agentFile(st, body: dict) -> dict:
    """A piece of a file that came with a message."""
    known(st, body)
    sha, at, size = body.get("sha"), number(body.get("at")), min(number(body.get("size")), 2_500_000)
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha):
        raise PanelError(400, "badInput")
    try:
        with open(hub.of(st.brain).dir / "files" / sha, "rb") as f:
            f.seek(at)
            return {"data": base64.b64encode(f.read(size)).decode()}
    except FileNotFoundError:
        raise PanelError(410, "noFile") from None


def agentGive(st, body: dict) -> dict:
    """A piece of a file an agent put into the chat: {sha, size, at, data}. The answer: how much of it is here."""
    machine, _ = known(st, body)
    sha, at, size = body.get("sha"), number(body.get("at")), number(body.get("size"))
    try:
        data = base64.b64decode(body.get("data") or "", validate=True)
    except (TypeError, ValueError):
        data = b""
    if not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha) or not data or not at + len(data) <= size <= hub.FILE_MAX:
        raise PanelError(400, "badInput")
    hub.room(st.brain)
    folder = hub.of(st.brain).dir / "files"
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"{sha}.{machine}"
    with hub.FILES:
        here = part.stat().st_size if part.exists() else 0
        if at != here and at:  # an answer was lost, or this server its data
            return {"at": here if here < size else 0}
        if not at and sum(f.stat().st_size for f in folder.iterdir() if f != part) + size > hub.FILES_MAX:
            raise PanelError(409, "diskFull")
        with open(part, "ab" if at else "wb") as f:
            f.write(data)
        store.private(part)
        if at + len(data) < size:
            return {"at": at + len(data)}
        if hashlib.sha256(part.read_bytes()).hexdigest() != sha:
            hub.Hub.remove(part)
            raise PanelError(400, "badInput")
        fsUtil.replace(part, folder / sha)
        os.utime(folder / sha)  # its days begin now
    return {"at": size}


def agentOff(st, body: dict) -> dict:
    """Switched off there: nothing of it stays here."""
    machine, _ = known(st, body)
    with hub.CHANGED:
        hub.of(st.brain).forget(machine)
    return {"ok": True}


ACTIONS = {"agent": heard(agent), "agentNews": heard(agentNews), "agentFile": agentFile, "agentGive": agentGive, "agentOff": agentOff}
