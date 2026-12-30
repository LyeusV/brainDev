"""HTTP layer of `brain web` (standard library only, served by serve.py): security, the built page (static/) and
routing. It knows no panel:
GET /api/<panel> -> panel.data(store, query) (GET /api/files/raw: a picture or PDF as it is), POST /api/<panel>/<action> -> panel.ACTIONS[action](store, body).

Two modes, one app:
- local (default): this computer only. security.Gate: 127.0.0.1, Host/Origin/Sec-Fetch-Site checks, one-time launch
  link -> HttpOnly SameSite=Strict cookie, CSRF header on every POST, CLI bearer for --status/--stop, idle stop.
- server (brain web --server, behind Cloudflare Tunnel + Access): access.Access checks the signed Cloudflare token
  and the allowed email on every request; Host and Origin must be the public host; POSTs carry a CSRF header bound
  to the user (HMAC). The CLI bearer still works from inside the container (127.0.0.1).
Requests run at the same time (serve.py: a thread each). Reading never waits: files are replaced whole, so a reader sees
the old or the new one. Panel writes run one at a time (Web.writing), but for a panel's SLOW actions (network); those
take their own locks. A write that carries an `op` (the page's id of that change, web/src/lib/queue.ts) is done once: sent
again because its answer was lost, it gets what the first one made (MADE) and the data as it is now.
"""

import errno
import hashlib
import hmac
import html
import json
import re
import secrets
import threading
import urllib.parse
from dataclasses import dataclass, field
from http.cookies import CookieError, SimpleCookie
from pathlib import Path

from core import features, fsUtil, lock, settings
from core.fsUtil import wellFormed
from install import update
from search import index
from web import caller, once, parts, security
from web.panels import PANELS, files
from web.panels.base import PanelError
from web.store import NotAllowed

STATIC_DIR = Path(__file__).resolve().parent / "static"
PAGE = "index.html"
MAX_BODY = 1_100_000  # a note up to ~1 MB from the editor
UPLOAD = re.compile(r"/api/(?:[a-z]+/upload|files/attach|capture/part)")  # the only POSTs whose body is a file, not JSON; its name ...: the query
RAW = "files/raw"  # the only GET under /api/ whose answer is a file, not JSON
BAD_NAME = (errno.EINVAL, errno.ENAMETOOLONG, errno.ENOTDIR, errno.EEXIST)  # a folder that is a file, a name too long
MAX_LINK = 8_000_000  # what a computer of the user sends at once
MAX_UPLOAD = 20 * 1024 * 1024  # a file in one request; bigger ones come in pieces (web/parts.py)
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' blob:; "
       "connect-src 'self'; font-src 'self'; manifest-src 'self'; worker-src 'self'; frame-src 'self'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")  # inline styles: the editor (CodeMirror) injects its theme
HEADERS = tuple((k, CSP if k == "Content-Security-Policy" else v) for k, v in security.HEADERS)
LOCKED_PAGE = ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>{title}</title></head><body>"
               "<p>Locked: run <code>brain web</code> again to open a new session.</p>"
               "<p>Kilitli: yeni oturum için <code>brain web</code> komutunu yeniden çalıştırın.</p></body></html>\n")
HOP_PAGE = ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><meta http-equiv=\"refresh\" content=\"0;url=/\">"
            "<title>{title}</title></head><body><p><a href=\"/\">{title}</a></p></body></html>\n")
LINK = "/api/link/"  # the user's own computers, with a Cloudflare service token (devices/link.py); nothing else is open to them
MADE = ("path", "hash", "made", "trashed", "task", "restored", "moved")  # of a write's answer: kept for the same one sent again
PAGE_TITLE = b"<title>Brain</title>"  # in the built index.html; the brain's title (core/settings.py) goes there
MANIFEST = "manifest.webmanifest"
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json",
         ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png",
         ".woff2": "font/woff2", ".woff": "font/woff", ".ico": "image/x-icon", ".html": "text/html; charset=utf-8"}


def maxBody(target: str) -> int:
    if target.startswith(LINK):
        return MAX_LINK
    if target.partition("?")[0] == "/api/capture/part":
        return parts.PIECE
    return MAX_UPLOAD if UPLOAD.fullmatch(target.partition("?")[0]) else MAX_BODY


@dataclass
class Response:
    status: int
    body: bytes = b""
    headers: dict = field(default_factory=dict)
    file: Path | None = None  # the body is this file, from start on, size bytes: read while it is sent (serve.py)
    start: int = 0
    size: int = 0


@dataclass
class Request:
    """One request: method, target (path?query), headers (get, get_all: email.message.Message as http.server
    gives) and read(n), which reads n bytes of the body."""
    method: str
    target: str
    headers: object
    read: object = None


def span(asked: str, size: int) -> tuple[int, int] | None:
    """The first and the last byte a Range header asks for ("bytes=0-", "bytes=5-9", "bytes=-5"); None: the whole file; ValueError:
    there is no such part."""
    m = re.fullmatch(r"bytes=(\d{0,15})-(\d{0,15})", asked.strip())
    if not m or m[0] == "bytes=-" or (m[1] and m[2] and int(m[2]) < int(m[1])):
        return None
    first, last = (int(m[1]), int(m[2] or size - 1)) if m[1] else (max(0, size - int(m[2])), size - 1)
    if first >= size or m[2] and not m[1] and not int(m[2]):
        raise ValueError(asked)
    return first, min(last, size - 1)


def noNumber(word: str):
    raise ValueError(word)  # NaN and Infinity: Python reads them, no browser does


def cookies(h) -> dict:
    out = {}
    for header in h.get_all("cookie") or []:
        try:
            jar = SimpleCookie()
            jar.load(header)
        except CookieError:
            continue
        out.update({k: m.value for k, m in jar.items()})
    return out


def staticFile(path: str) -> Path | None:
    """A built file of the page (not index.html), or None; never outside STATIC_DIR."""
    if not path or path == PAGE or ".." in path.split("/") or "\\" in path:
        return None
    f = (STATIC_DIR / path).resolve()
    if STATIC_DIR.resolve() not in f.parents or not f.is_file() or f.suffix not in TYPES:
        return None
    return f


class Web:
    def __init__(self, store, version: str, readOnly: bool = False, gate: security.Gate | None = None,
                 access=None, port: int = 0, onStop=None):
        self.store, self.version, self.readOnly = store, version, bool(readOnly)
        self.gate = gate or security.Gate(port)
        self.access = access
        store.server = access is not None
        self.onStop = onStop or (lambda: None)
        self.secret = secrets.token_bytes(32)
        self.writing = threading.Lock()

    # --- responses ---
    @staticmethod
    def send(status: int, body: bytes = b"", contentType: str = "application/json; charset=utf-8",
             headers: dict | None = None, cache: str = "no-store") -> Response:
        r = Response(status, body, {"Content-Type": contentType, **dict(HEADERS)})
        r.headers["Cache-Control"] = cache
        r.headers.update(headers or {})
        return r

    def sendFile(self, h, path: Path, contentType: str, headers: dict) -> Response:
        """A file, or the part of it a player asks for."""
        size, asked = path.stat().st_size, h.get("Range") if h.get("If-Range") is None else None
        headers = {**headers, "Accept-Ranges": "bytes"}
        try:
            part = span(asked, size) if asked else None
        except ValueError:
            return self.send(416, b"", contentType, {**headers, "Content-Range": f"bytes */{size}"})
        first, last = part or (0, size - 1)
        r = self.send(206 if part else 200, b"", contentType, {**headers, **({"Content-Range": f"bytes {first}-{last}/{size}"} if part else {})})
        r.file, r.start, r.size = path, first, last - first + 1
        return r

    def framed(self, body: bytes, contentType: str, headers: dict) -> Response:
        return self.send(200, body, contentType, headers)

    def json(self, status: int, data) -> Response:
        return self.send(status, json.dumps(data, ensure_ascii=False).encode("utf-8", "replace"))  # a file name on Linux may be no UTF-8

    def fail(self, status: int, code: str) -> Response:
        return self.json(status, {"error": code})

    def panels(self) -> dict:
        """The panels of the page, with those of the features that are switched on."""
        return {**PANELS, **features.panels(self.store.brain, self.access is not None)}

    # --- the brain's title (settings.json) ---
    def title(self) -> str:
        return settings.title(self.store.brain)

    def newer(self) -> str:
        """A newer version of brain, for the page; it looks for one now and then (the next answer has it)."""
        update.lookAhead()
        return update.newer(self.store.brain)

    def titled(self, template: str) -> bytes:
        return template.replace("{title}", html.escape(self.title())).encode("utf-8")

    def page(self) -> Response:
        body = (STATIC_DIR / PAGE).read_bytes()
        body = body.replace(PAGE_TITLE, b"<title>" + html.escape(self.title()).encode("utf-8") + b"</title>", 1)
        return self.send(200, body, "text/html; charset=utf-8", cache="no-cache")

    def manifest(self) -> Response:
        data = json.loads((STATIC_DIR / MANIFEST).read_text(encoding="utf-8"))
        data["name"] = data["short_name"] = self.title()
        if self.access is None:  # the Share menu goes through the service worker, which only a server's page has
            data.pop("share_target", None)
        return self.send(200, json.dumps(data, ensure_ascii=False).encode("utf-8"), TYPES[".webmanifest"], cache="no-cache")

    # --- who ---
    def serverRefuse(self, h, method: str) -> str | None:
        hosts = h.get_all("host") or []
        local = {f"127.0.0.1:{self.gate.port}", f"localhost:{self.gate.port}"}
        if len(hosts) != 1 or hosts[0].strip().lower() not in {self.access.host} | local:
            return "wrongHost"
        origin = h.get("origin")
        if origin is not None and origin.strip().lower() != f"https://{self.access.host}":
            return "otherSite"
        # A top-level page load may come from elsewhere (the Access login redirect, a bookmark page): it only reads.
        navigation = method in ("GET", "HEAD") and (h.get("sec-fetch-mode") or "").strip().lower() == "navigate"
        if self.gate.crossSite(h) and not navigation:
            return "otherSite"
        return None

    def csrfFor(self, who: str) -> str:
        return hmac.new(self.secret, who.encode("utf-8"), hashlib.sha256).hexdigest()

    # --- the one handler ---
    def handle(self, request: Request) -> Response:
        h = request.headers
        url = urllib.parse.urlsplit(request.target)
        path = url.path
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        body = b""
        if request.method == "POST":
            length = h.get("content-length")
            if length is None or not length.isdecimal() or h.get("transfer-encoding"):
                return self.fail(411 if length is None else 400, "badBody")
            if int(length) > maxBody(request.target):
                return self.fail(413, "bodyTooBig")
            body = request.read(int(length)) if request.read else b""
            if len(body) != int(length):
                return self.fail(400, "badBody")
        server = self.access is not None
        who = None  # server mode: the email; local: the session cookie
        bearer = self.gate.bearerOk(h) and h.get("origin") is None
        if server:
            why = self.serverRefuse(h, request.method)
            if why:
                return self.fail(403, why)
            if path.startswith(LINK) and not bearer:
                return self.link(h, path[len(LINK):], body) if request.method == "POST" else self.fail(404, "notFound")
            who = None if bearer else self.access.identity(h, cookies(h))
            if who is None and not bearer and path != "/api/proof":
                return self.fail(401, "noAccess")
        else:
            why = self.gate.refuse(h, self.gate.launchNavigation(h, path, query))
            if why:
                return self.fail(403, why)
        caller.put(h, trusted=server)
        if request.method in ("GET", "HEAD"):
            return self.get(h, path, query, who)
        return self.post(h, path, body, who, bearer, query)

    def link(self, h, action: str, body: bytes) -> Response:
        """One of the user's computers, known by its service token. A browser never gets here: it sends an Origin."""
        service = self.access.service(h)
        if service is None or h.get("origin") is not None:
            return self.fail(401, "noAccess")
        if "devices" not in features.panels(self.store.brain):
            return self.fail(404, "notFound")
        from devices import link  # noqa: PLC0415
        try:
            data = wellFormed(json.loads(body.decode("utf-8") or "{}", parse_constant=noNumber))
        except (UnicodeDecodeError, ValueError, RecursionError):
            data = None
        actions = {**link.ACTIONS, **features.links(self.store.brain)}
        if not isinstance(data, dict) or action not in actions:
            return self.fail(400 if action in actions else 404, "badBody" if action in actions else "notFound")
        caller.put(h, trusted=True, service=service)
        return self.route(lambda: actions[action](self.store, data))

    def get(self, h, path: str, query: dict, who) -> Response:
        server = self.access is not None
        if path == "/" + MANIFEST:
            return self.manifest()
        if (f := staticFile(path.lstrip("/"))) is not None:
            cache = "public, max-age=31536000, immutable" if path.startswith("/assets/") else "no-cache"
            return self.send(200, f.read_bytes(), TYPES[f.suffix], cache=cache)
        if path == "/":
            return self.page() if server else self.localPage(h, query.get("token", ""))
        if path == "/api/proof":
            nonce = query.get("n", "")
            if not 16 <= len(nonce) <= 128:
                return self.fail(400, "badInput")
            return self.json(200, {"proof": security.proof(self.gate.token, nonce)})
        if not path.startswith("/api/"):
            return self.fail(404, "notFound")
        if not server:
            who = self.gate.session(h)
            if not (who or self.gate.bearerOk(h)):
                return self.fail(401, "noSession")
            if who:  # `brain web --status` from a terminal is not use of the page
                self.gate.touch()
        name = path[len("/api/"):]
        if name == "status":
            csrf = self.csrfFor(who) if server and who else self.gate.sessions.get(who or "", "")
            return self.json(200, {"brain": self.store.brain.name, "brainId": index.brainKey(self.store.brain), "title": self.title(), "version": self.version, "newer": self.newer(), "readOnly": self.readOnly,
                                   "mode": "server" if server else "local", "user": who if server else "",
                                   "idleMinutes": 0 if server else security.IDLE_SECONDS // 60,
                                   "panels": list(self.panels()), "off": [n for n in features.NAMES if features.there(n) and n not in self.panels()], "csrf": csrf})
        if name == RAW:
            out = self.route(lambda: self.sendFile(h, *files.raw(self.store, query)))
            if out.status == 404 and (h.get("Sec-Fetch-Mode") or "").strip().lower() == "navigate":  # a link in a note: gone, or too big
                where = urllib.parse.quote(files.place(self.store, query))  # the page says which
                return self.send(303, b"", "text/plain; charset=utf-8", {"Location": f"/#files/{where}"})
            return out
        name, _, part = name.partition("/")
        panel = self.panels().get(name)
        if part:  # a page of a feature that brings its own headers (panel/window.py)
            page = getattr(panel, "PAGES", {}).get(part)
            return self.route(lambda: self.framed(*page(self.store, query)) if page else None)
        return self.route(lambda: panel.data(self.store, query) if panel else None)

    def localPage(self, h, token: str) -> Response:
        html = "text/html; charset=utf-8"
        if token:
            cookie = self.gate.useLaunchToken(token)
            if not cookie:
                return self.send(401, self.titled(LOCKED_PAGE), html)
            setCookie = {"Set-Cookie": self.gate.setCookie(cookie)}
            if self.gate.crossSite(h):  # a redirect would keep the cross-site start; the Strict cookie would not go
                return self.send(200, self.titled(HOP_PAGE), html, setCookie)
            return self.send(303, b"", "text/plain; charset=utf-8", {**setCookie, "Location": "/"})
        if not self.gate.session(h):
            return self.send(401, self.titled(LOCKED_PAGE), html)
        self.gate.touch()
        return self.page()

    def route(self, handler) -> Response:
        try:
            result = handler()
        except PanelError as e:
            return self.fail(e.status, e.code)
        except NotAllowed:
            return self.fail(403, "notAllowed")
        except FileNotFoundError:  # moved or deleted between two looks
            return self.fail(404, "notFound")
        except PermissionError as e:
            locked = any(f and fsUtil.readOnly(f) for f in (e.filename, e.filename2))
            return self.fail(403 if locked else 503, "fileReadOnly" if locked else "busy")
        except (lock.Busy, fsUtil.Changed):  # nothing was written; the page sends it again later
            return self.fail(503, "busy")
        except fsUtil.WriteRefused:  # a name Windows cannot hold, a place outside
            return self.fail(400, "badInput")
        except Exception as e:  # the page shows a short reason; nothing else leaves the process
            if isinstance(e, OSError) and (e.errno in BAD_NAME or getattr(e, "winerror", 0) == 123):
                return self.fail(400, "badInput")
            return self.json(500, {"error": "serverError", "detail": f"{type(e).__name__}: {e}"[:300]})
        if isinstance(result, Response):
            return result
        return self.fail(404, "notFound") if result is None else self.json(200, result)

    def post(self, h, path: str, body: bytes, who, bearer: bool, query: dict) -> Response:
        server = self.access is not None
        if bearer:  # the CLI (brain web --status/--stop)
            if path == "/api/stop":
                self.onStop()
                return self.json(200, {"stopping": True})
            if path == "/api/launch" and not server:
                return self.json(200, {"token": self.gate.newLaunchToken()})
            return self.fail(404, "notFound")
        if server:
            if h.get("origin") is None:
                return self.fail(403, "noOrigin")
            csrfOk = security.same(h.get(security.CSRF_HEADER) or "", self.csrfFor(who))
        else:
            who = self.gate.session(h)
            if not who:
                return self.fail(401, "noSession")
            if h.get("origin") is None:
                return self.fail(403, "noOrigin")
            csrfOk = self.gate.csrfOk(who, h)
        kind = "application/octet-stream" if UPLOAD.fullmatch(path) else "application/json"
        if (h.get("content-type") or "").split(";")[0].strip().lower() != kind:
            return self.fail(415, "notJson")
        if not csrfOk:
            return self.fail(403, "badCsrf")
        try:
            data = {**query, "bytes": body} if UPLOAD.fullmatch(path) else wellFormed(json.loads(body.decode("utf-8") or "{}", parse_constant=noNumber))
        except (UnicodeDecodeError, ValueError, RecursionError):
            data = None
        if not isinstance(data, dict):
            return self.fail(400, "badBody")
        if not server:
            self.gate.touch()
        if path == "/api/ping":
            return self.json(200, {"ok": True})
        if path == "/api/stop":
            if server:
                return self.fail(404, "notFound")  # the container is stopped by docker, not by the page
            self.onStop()
            return self.json(200, {"stopping": True})
        parts = path[len("/api/"):].split("/") if path.startswith("/api/") else []
        panel = self.panels().get(parts[0]) if len(parts) == 2 else None
        action = getattr(panel, "ACTIONS", {}).get(parts[1]) if panel else None
        if action is None:
            return self.fail(404, "notFound")
        if parts[1] in getattr(panel, "READS", ()):  # asks for more than fits in an address; writes nothing
            return self.route(lambda: action(self.store, data))
        if self.readOnly:
            return self.fail(403, "readOnly")
        if parts[1] in getattr(panel, "SLOW", ()):
            return self.route(lambda: action(self.store, data))
        with self.writing:
            return self.route(lambda: self.doneOnce(panel, action, data))

    def doneOnce(self, panel, action, data: dict):
        op = data.pop("op", None)
        if not isinstance(op, str) or not once.ID.match(op):
            return action(self.store, data)
        made = once.before(self.store, f"op.{op}")
        if made is None:
            out = action(self.store, data)
            once.done(self.store, f"op.{op}", json.dumps({k: out[k] for k in MADE if k in out}))
            return out
        try:
            made = json.loads(made)
            now = panel.data(self.store, {"path": made["path"]} if made.get("path") else {})
        except (ValueError, PanelError, NotAllowed, OSError):  # what it made is gone again
            now = {}
        return {**now, **(made if isinstance(made, dict) else {}), "again": True}

