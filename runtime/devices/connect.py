"""This computer's way to the brain's web page on a server: `brain connect`. It calls out over https, nothing calls in.
<data>/connect/<brain key>.json (this user's, outside the brain, not synced): the address, the Cloudflare service token, this
computer's id and name, the devices approved here."""

import getpass
import hashlib
import json
import platform
import re
import secrets
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from core import fsUtil, paths


class LinkError(Exception):
    """code: "offline" (try later), "access" (Cloudflare did not let us in), "off" (nothing there takes it), or the server's word."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code} {detail}".strip())
        self.code = code


def file(brain: Path) -> Path:
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "connect" / f"{key}.json"


def read(brain: Path) -> dict | None:
    try:
        data = json.loads(fsUtil.readText(file(brain)))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and all(isinstance(data.get(k), str) for k in ("url", "id", "secret", "machine")) else None


def write(brain: Path, data: dict) -> None:
    path = file(brain)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch(mode=0o600)
    fsUtil.atomicWrite(path, json.dumps(data, indent=1) + "\n")
    try:
        path.chmod(0o600)
    except OSError:
        pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):  # the login page: the token was not taken, and it must not be sent anywhere else
        return None


def ask(conn: dict, action: str, body: dict | None = None, timeout: float = 40) -> dict:
    """POST /api/link/<action>; LinkError when it did not work."""
    text = json.dumps({"machine": conn["machine"], "name": conn.get("name", ""), "os": platform.system(), **(body or {})}).encode("utf-8")
    r = urllib.request.Request(f"{conn['url']}/api/link/{action}", data=text, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": "brain", "CF-Access-Client-Id": conn["id"], "CF-Access-Client-Secret": conn["secret"]})
    try:
        with urllib.request.build_opener(NoRedirect).open(r, timeout=timeout) as answer:
            data = json.loads(answer.read(5_000_000))
    except urllib.error.HTTPError as e:
        with e:
            try:
                code = json.loads(e.read(100_000)).get("error", "")
            except (ValueError, OSError, AttributeError):
                code = ""
        if e.code in (301, 302, 303, 307, 308) or e.code in (401, 403) and code in ("", "noAccess"):
            raise LinkError("access") from None
        if e.code == 404:
            raise LinkError("off") from None
        raise LinkError(code if code and e.code < 500 and e.code != 429 else "offline", str(e.code)) from None
    except (OSError, ValueError):
        raise LinkError("offline") from None
    if not isinstance(data, dict):
        raise LinkError("offline")
    return data


WHY = {
    "offline": "no answer from {url}. Is the address right and the server on?",
    "access": "Cloudflare did not let this computer in. Check the service token, the policy (action: Service Auth) and BRAIN_WEB_SERVICES "
              "in env.brainWeb on the server (README, notifications).",
    "off": "{url} answers, but takes no computers: switch a feature on first (brain feature on notify), wait for the sync, and check "
           "that the server runs this version.",
    "otherService": "this computer was connected with another service token before: remove it on the page (Settings > Devices), then try again.",
}


def why(e: LinkError, conn: dict) -> str:
    return WHY.get(e.code, f"the server refused: {e}").format(url=conn["url"])


def hello(brain: Path, conn: dict) -> dict:
    """Tells the server which devices are approved here; one the user took away on the page is no longer approved."""
    from devices import codes  # noqa: PLC0415
    answer = ask(conn, "hello", {"approved": list(codes.approved(brain))})
    for ident in answer.get("revoked", []):
        codes.forget(brain, ident)
    return answer


def run(brain: Path, action: str | None, value: str | None) -> int:
    """brain connect <https://address> | brain connect status | brain connect off"""
    conn = read(brain)
    if action in (None, "status"):
        if not conn:
            print("not connected: brain connect <https address of your brain's page>")
            return 0
        try:
            hello(brain, conn)
            print(f"connected to {conn['url']} as {conn['name']}")
            return 0
        except LinkError as e:
            print(f"{conn['url']} ({conn['name']}): {why(e, conn)}")
            return 1
    if action == "off":
        if conn:
            write(brain, {})
            file(brain).unlink()
        print("connection removed from this computer. The page still lists it: Settings > Devices > Remove."
              if conn else "not connected")
        return 0
    address = urllib.parse.urlsplit(action if "://" in action else f"https://{action}")
    local = address.hostname in ("127.0.0.1", "localhost")
    if address.scheme != "https" and not local or not address.hostname:
        print("error: give the https address of the page, e.g. https://brain.example.com", file=sys.stderr)
        return 1
    url = f"{address.scheme}://{address.netloc}"
    print("Cloudflare service token (README, notifications). It stays on this computer, outside the brain.")
    try:
        ident = input("Client ID: ").strip()
        secret = getpass.getpass("Client Secret (not shown): ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nnothing changed")
        return 1
    ident, secret = (re.sub(r"(?i)^CF-Access-Client-(?:Id|Secret):\s*", "", x) for x in (ident, secret))  # copied with the header's name
    new = {"url": url, "id": ident, "secret": secret, "machine": (conn or {}).get("machine") or secrets.token_hex(8),
           "name": value or (conn or {}).get("name") or socket.gethostname()[:40], **{k: conn[k] for k in ("approved",) if conn and k in conn}}
    try:
        ask(new, "hello")
    except LinkError as e:
        print(f"error: {why(e, new)}", file=sys.stderr)
        return 1
    write(brain, new)
    print(f"connected to {url} as {new['name']}")
    return 0
