"""Who sent the request that is being answered, for the panels that write a log of it (devices/). A thread answers one request
at a time, so it is kept there. ip and country come from Cloudflare's headers: only in server mode, behind the tunnel."""

import threading

_now = threading.local()


def put(headers, trusted: bool, service: str = "") -> None:
    get = (lambda k: (headers.get(k) or "").strip()[:80]) if trusted else (lambda k: "")
    _now.value = {"ip": get("cf-connecting-ip"), "country": get("cf-ipcountry").upper()[:2], "service": service, "csrf": headers.get("x-brain-csrf") or ""}


def now() -> dict:
    return getattr(_now, "value", None) or {"ip": "", "country": "", "service": "", "csrf": ""}
