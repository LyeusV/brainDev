"""/api/notify: a device switches its notifications on or off and fetches their texts (web/src/features/notify/)."""

from devices import p256, store
from notify import push
from web.panels.base import PanelError

NAME = "notify"
MOST = 5  # shown one by one; more than these: the newest


def data(st, query: dict) -> dict:
    """No device: this server's public key. device, after: the notices since that number, for the service worker."""
    if not query.get("device"):
        return {"key": p256.publicOf(push.key(st.brain))}
    d = store.read(st.brain)
    device = d["devices"].get(query["device"])
    if not device:
        raise PanelError(404, "notFound")
    after = int(query["after"]) if query.get("after", "").isdecimal() else d["seq"] - 1
    if after > d["seq"]:
        after = 0  # this server's data was lost and counts from the start again
    items = [n for n in d["notices"] if n["seq"] > after and n.get("skip") != query["device"]]
    plain = device.get("detail", True)
    return {"seq": d["seq"], "lang": device.get("lang", "en"), "more": max(0, len(items) - MOST),
            "items": [{k: n.get(k, "") for k in (("seq", "kind", "at", "title", "text", "machine") if plain else ("seq", "kind", "at"))} | ({"to": n["to"]} if n.get("to") else {}) for n in items[-MOST:]]}


def change(st, body: dict, what) -> dict:
    with store.edit(st.brain) as d:
        device = d["devices"].get(body.get("device")) if isinstance(body.get("device"), str) else None
        if not device:
            raise PanelError(404, "notFound")
        what(device)
        return {"on": bool(device.get("push")), "detail": device.get("detail", True), "seq": d["seq"]}


def on(st, body: dict) -> dict:
    if not push.isService(body.get("endpoint")):
        raise PanelError(400, "badInput")
    return change(st, body, lambda d: d.update(push=body["endpoint"]))


def off(st, body: dict) -> dict:
    return change(st, body, lambda d: d.pop("push", None))


def detail(st, body: dict) -> dict:
    return change(st, body, lambda d: d.update(detail=body.get("on") is not False))


def test(st, body: dict) -> dict:
    out = change(st, body, lambda d: None)
    push.tell(st.brain, "test", "")
    return out


ACTIONS = {"on": on, "off": off, "detail": detail, "test": test}
READS = tuple(ACTIONS)  # nothing of it is written into the brain
