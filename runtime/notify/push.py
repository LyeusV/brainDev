"""Web Push (RFC 8030) without a payload: the browser's push service (Google, Mozilla, Apple, Microsoft) only learns that there is
something; the page's service worker then asks this server for the text (panel.py). So no text leaves the user's own server
and no payload encryption is needed. Each push is signed with this server's key (VAPID, RFC 8292)."""

import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from devices import p256, store

KEEP, KEEP_DAYS = 200, 7  # notices a device can still fetch
TTL = 86400  # seconds the push service keeps it for a phone that is off
CONTACT = "https://github.com/LyeusV/brainDev"  # VAPID wants a contact; the user's own address is nobody's business
# The only places a push goes to: an address from a request must not make this server call anything else.
SERVICES = ("fcm.googleapis.com", "updates.push.services.mozilla.com", ".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")
RETRY = (5, 30, 120)


def isService(url) -> bool:
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port
    except (ValueError, TypeError, AttributeError):
        return False
    host = (u.hostname or "").lower()
    return bool(u.scheme == "https" and port in (None, 443) and not u.username and re.fullmatch(r"[a-z0-9.-]+", host) and len(url) < 2000 and url.isascii() and url.isprintable() and " " not in url
            and any(host == s or s.startswith(".") and host.endswith(s) for s in SERVICES))


def key(brain: Path) -> str:
    """This server's private key, made at the first use."""
    with store.edit(brain) as data:
        if not isinstance(data.get("vapid"), str):
            data["vapid"] = p256.newKey()
        return data["vapid"]


def authorization(private: str, endpoint: str, now: float | None = None) -> str:
    u = urllib.parse.urlsplit(endpoint)
    head = p256.b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    body = p256.b64(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(now or time.time()) + 12 * 3600, "sub": CONTACT}).encode())
    signed = f"{head}.{body}"
    return f"vapid t={signed}.{p256.b64(p256.sign(private, signed.encode()))}, k={p256.publicOf(private)}"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def post(endpoint: str, private: str) -> int:
    """The push service's status; 0: no answer."""
    r = urllib.request.Request(endpoint, data=b"", method="POST", headers={"Authorization": authorization(private, endpoint), "TTL": str(TTL),
                                                                          "Urgency": "high", "Content-Length": "0", "User-Agent": "brain"})
    try:
        with urllib.request.build_opener(NoRedirect).open(r, timeout=15) as answer:
            return answer.status
    except urllib.error.HTTPError as e:
        e.close()
        return e.code
    except (OSError, ValueError, http.client.HTTPException):
        return 0


def tell(brain: Path, kind: str, title: str, text: str = "", machine: str = "", skip: str = "", op: str = "", at: int | None = None, to: str = "") -> bool:
    """Write the notice down and wake the devices, in the background. op: the same one again is told once. to: the screen a tap opens."""
    now = int(time.time())
    with store.edit(brain) as data:
        if op and any(n.get("op") == op for n in data["notices"]):
            return True
        data["seq"] += 1
        data["notices"] = [n for n in data["notices"] if n["got"] > now - KEEP_DAYS * 86400][-KEEP + 1:]
        data["notices"].append({"seq": data["seq"], "kind": kind, "title": title, "text": text, "machine": machine, "skip": skip, "op": op, "to": to,
                                "at": at or now, "got": now})
        wake = [(k, d["push"]) for k, d in data["devices"].items() if d.get("push") and k != skip]
    if wake:
        threading.Thread(target=wakeAll, args=(brain, wake), daemon=True).start()
    return True


def wakeAll(brain: Path, wake: list, pause=time.sleep) -> None:
    private = key(brain)
    for wait in (0, *RETRY):
        if wait:
            pause(wait)
        left = []
        for ident, endpoint in wake:
            status = post(endpoint, private)
            if status in (404, 410):  # the browser gave it up
                with store.edit(brain) as data:
                    if data["devices"].get(ident, {}).get("push") == endpoint:
                        del data["devices"][ident]["push"]
            elif status == 0 or status == 429 or status >= 500:
                left.append((ident, endpoint))
        wake = left
        if not wake:
            return
