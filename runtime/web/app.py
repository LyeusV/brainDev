"""HTTP layer of `brain web` (FastAPI): security, the built page (static/) and routing. It knows no panel:
GET /api/<panel> -> panel.data(store, query), POST /api/<panel>/<action> -> panel.ACTIONS[action](store, body).

Two modes, one app:
- local (default): this computer only. security.Gate: 127.0.0.1, Host/Origin/Sec-Fetch-Site checks, one-time launch
  link -> HttpOnly SameSite=Strict cookie, CSRF header on every POST, CLI bearer for --status/--stop, idle stop.
- server (brain web --server, behind Cloudflare Tunnel + Access): access.Access checks the signed Cloudflare token
  and the allowed email on every request; Host and Origin must be the public host; POSTs carry a CSRF header bound
  to the user (HMAC). The CLI bearer still works from inside the container (127.0.0.1).
Handlers are `async` and call the panels directly, so requests run one at a time: panel writes never race here.
"""

import hashlib
import hmac
import json
import secrets
import urllib.parse
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import Response

from web import security
from web.panels import PANELS
from web.panels.base import PanelError
from web.store import NotAllowed

STATIC_DIR = Path(__file__).resolve().parent / "static"
PAGE = "index.html"
MAX_BODY = 1_100_000  # a note up to ~1 MB from the editor
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self'; font-src 'self'; manifest-src 'self'; worker-src 'self'; base-uri 'none'; "
       "form-action 'none'; frame-ancestors 'none'")  # inline styles: the editor (CodeMirror) injects its theme
HEADERS = tuple((k, CSP if k == "Content-Security-Policy" else v) for k, v in security.HEADERS)
LOCKED_PAGE = ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>LyeusV brain</title></head><body>"
               "<p>Locked: run <code>brain web</code> again to open a new session.</p>"
               "<p>Kilitli: yeni oturum için <code>brain web</code> komutunu yeniden çalıştırın.</p></body></html>\n")
HOP_PAGE = ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><meta http-equiv=\"refresh\" content=\"0;url=/\">"
            "<title>LyeusV brain</title></head><body><p><a href=\"/\">LyeusV brain</a></p></body></html>\n")
TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".json": "application/json",
         ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml", ".png": "image/png",
         ".woff2": "font/woff2", ".woff": "font/woff", ".ico": "image/x-icon", ".html": "text/html; charset=utf-8"}


class Headers:
    """Starlette headers as the Gate reads them (get, get_all)."""

    def __init__(self, request: Request):
        self.h = request.headers

    def get(self, name: str, default=None):
        return self.h.get(name, default)

    def get_all(self, name: str) -> list[str]:
        return self.h.getlist(name)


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
        self.onStop = onStop or (lambda: None)
        self.secret = secrets.token_bytes(32)

    # --- responses ---
    @staticmethod
    def send(status: int, body: bytes = b"", contentType: str = "application/json; charset=utf-8",
             headers: dict | None = None, cache: str = "no-store") -> Response:
        r = Response(content=body, status_code=status, media_type=None)
        r.headers["Content-Type"] = contentType
        for k, v in HEADERS:
            r.headers[k] = v
        r.headers["Cache-Control"] = cache
        for k, v in (headers or {}).items():
            r.headers[k] = v
        return r

    def json(self, status: int, data) -> Response:
        return self.send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def fail(self, status: int, code: str) -> Response:
        return self.json(status, {"error": code})

    def page(self) -> Response:
        return self.send(200, (STATIC_DIR / PAGE).read_bytes(), "text/html; charset=utf-8")

    # --- who ---
    def serverRefuse(self, h: Headers, method: str) -> str | None:
        hosts = h.get_all("host")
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
    async def handle(self, request: Request) -> Response:
        h = Headers(request)
        url = urllib.parse.urlsplit(str(request.url))
        path = url.path
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        body = b""
        if request.method == "POST":
            length = h.get("content-length")
            if length is None or not length.isdecimal():
                return self.fail(411 if length is None else 400, "badBody")
            if int(length) > MAX_BODY:
                return self.fail(413, "bodyTooBig")
            body = await request.body()
        server = self.access is not None
        who = None  # server mode: the email; local: the session cookie
        bearer = self.gate.bearerOk(h) and h.get("origin") is None
        if server:
            why = self.serverRefuse(h, request.method)
            if why:
                return self.fail(403, why)
            who = None if bearer else self.access.identity(h, request.cookies)
            if who is None and not bearer and path != "/api/proof":
                return self.fail(401, "noAccess")
        else:
            why = self.gate.refuse(h, self.gate.launchNavigation(h, path, query))
            if why:
                return self.fail(403, why)
        if request.method in ("GET", "HEAD"):
            return self.get(h, path, query, who)
        return self.post(h, path, body, who, bearer)

    def get(self, h: Headers, path: str, query: dict, who) -> Response:
        server = self.access is not None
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
            return self.json(200, {"brain": self.store.brain.name, "version": self.version, "readOnly": self.readOnly,
                                   "mode": "server" if server else "local", "user": who if server else "",
                                   "idleMinutes": 0 if server else security.IDLE_SECONDS // 60,
                                   "panels": list(PANELS), "csrf": csrf})
        panel = PANELS.get(name)
        return self.route(lambda: panel.data(self.store, query) if panel else None)

    def localPage(self, h: Headers, token: str) -> Response:
        html = "text/html; charset=utf-8"
        if token:
            cookie = self.gate.useLaunchToken(token)
            if not cookie:
                return self.send(401, LOCKED_PAGE.encode("utf-8"), html)
            setCookie = {"Set-Cookie": self.gate.setCookie(cookie)}
            if self.gate.crossSite(h):  # a redirect would keep the cross-site start; the Strict cookie would not go
                return self.send(200, HOP_PAGE.encode("utf-8"), html, setCookie)
            return self.send(303, b"", "text/plain; charset=utf-8", {**setCookie, "Location": "/"})
        if not self.gate.session(h):
            return self.send(401, LOCKED_PAGE.encode("utf-8"), html)
        self.gate.touch()
        return self.page()

    def route(self, handler) -> Response:
        try:
            result = handler()
        except PanelError as e:
            return self.fail(e.status, e.code)
        except NotAllowed:
            return self.fail(403, "notAllowed")
        except Exception as e:  # the page shows a short reason; nothing else leaves the process
            return self.json(500, {"error": "serverError", "detail": f"{type(e).__name__}: {e}"[:300]})
        return self.fail(404, "notFound") if result is None else self.json(200, result)

    def post(self, h: Headers, path: str, body: bytes, who, bearer: bool) -> Response:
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
        if (h.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            return self.fail(415, "notJson")
        if not csrfOk:
            return self.fail(403, "badCsrf")
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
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
        panel = PANELS.get(parts[0]) if len(parts) == 2 else None
        action = getattr(panel, "ACTIONS", {}).get(parts[1]) if panel else None
        if action is None:
            return self.fail(404, "notFound")
        if self.readOnly:
            return self.fail(403, "readOnly")
        return self.route(lambda: action(self.store, data))


def create(web: Web) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.api_route("/{path:path}", methods=["GET", "HEAD", "POST"], include_in_schema=False)
    async def everything(request: Request, path: str) -> Response:  # noqa: ARG001 (path is in request.url)
        return await web.handle(request)

    return app

