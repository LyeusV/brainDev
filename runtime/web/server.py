"""HTTP server of `brain web`: security (security.Gate), static files and routing. It knows no panel:
GET /api/<panel> -> panel.data(store, query), POST /api/<panel>/<action> -> panel.ACTIONS[action](store, body).

Server routes: GET /api/status (page start), GET /api/proof?n= (CLI asks the server to prove it holds the token),
POST /api/stop (page, CSRF; or CLI, bearer), POST /api/launch (CLI, bearer: a new one-time launch token).
One request at a time (HTTPServer is single-threaded), so panel writes never race each other here.
"""

import json
import socket
import socketserver
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from web import security
from web.panels import PANELS
from web.panels.base import PanelError
from web.store import NotAllowed

STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC = {"/app.css": ("app.css", "text/css; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"),
          "/i18n.json": ("i18n.json", "application/json; charset=utf-8")}
PAGE = "index.html"
MAX_BODY = 64 * 1024
LOCKED_PAGE = ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><title>LyeusV brain</title></head><body>"
               "<p>Locked: run <code>brain web</code> again to open a new session.</p>"
               "<p>Kilitli: yeni oturum için <code>brain web</code> komutunu yeniden çalıştırın.</p></body></html>\n")
HOP_PAGE = ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><meta http-equiv=\"refresh\" content=\"0;url=/\">"
            "<title>LyeusV brain</title></head><body><p><a href=\"/\">LyeusV brain</a></p></body></html>\n")


class WebServer(HTTPServer):
    allow_reuse_address = False  # Windows: SO_REUSEADDR would let a second listener share the port

    def __init__(self, port: int, store, readOnly: bool = False, version: str = ""):
        self.store, self.readOnly, self.version = store, bool(readOnly), version
        super().__init__((security.HOST, port), Handler)
        self.port = self.server_address[1]
        self.gate = security.Gate(self.port)

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)  # HTTPServer's own asks getfqdn(), a slow DNS lookup
        self.server_name, self.server_port = security.HOST, self.server_address[1]

    def stopSoon(self) -> None:
        threading.Thread(target=self.shutdown, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    server_version = "LyeusVBrain"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def handle(self):
        try:
            super().handle()
        except (ConnectionError, TimeoutError, socket.timeout):
            pass

    def log_message(self, format, *args):
        pass  # a request line can carry the launch token

    def end_headers(self):
        for name, value in security.HEADERS:
            self.send_header(name, value)
        super().end_headers()

    # --- responses ---
    def send(self, status: int, body: bytes, contentType: str = "application/json; charset=utf-8", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", contentType)
        self.send_header("Content-Length", str(len(body)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, status: int, data) -> None:
        self.send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    def fail(self, status: int, code: str) -> None:
        self.json(status, {"error": code})

    def readBody(self) -> bytes | None:
        """A bounded body, read before any refusal (a Windows socket closed with unread bytes resets)."""
        length = self.headers.get("Content-Length")
        if self.headers.get("Transfer-Encoding") or length is None or not length.isdecimal():
            self.close_connection = True
            self.fail(411 if length is None else 400, "badBody")
            return None
        if int(length) > MAX_BODY:
            self.close_connection = True
            self.fail(413, "bodyTooBig")
            return None
        body = self.rfile.read(int(length)) if int(length) else b""
        if len(body) != int(length):
            self.close_connection = True
            self.fail(400, "badBody")
            return None
        return body

    @property
    def gate(self) -> security.Gate:
        return self.server.gate

    # --- GET ---
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        why = self.gate.refuse(self.headers, self.gate.launchNavigation(self.headers, url.path, query))
        if why:
            self.fail(403, why)
            return
        if url.path in STATIC:
            name, contentType = STATIC[url.path]
            self.send(200, (STATIC_DIR / name).read_bytes(), contentType)
            return
        if url.path == "/":
            self.page(query.get("token", ""))
            return
        if url.path == "/api/proof":
            nonce = query.get("n", "")
            if not 16 <= len(nonce) <= 128:
                self.fail(400, "badInput")
                return
            self.json(200, {"proof": security.proof(self.gate.token, nonce)})
            return
        if not url.path.startswith("/api/"):
            self.fail(404, "notFound")
            return
        session = self.gate.session(self.headers)
        if not (session or self.gate.bearerOk(self.headers)):
            self.fail(401, "noSession")
            return
        if session:  # `brain web --status` from a terminal is not use of the page
            self.gate.touch()
        name = url.path[len("/api/"):]
        if name == "status":
            self.json(200, {"brain": self.server.store.brain.name, "version": self.server.version,
                            "readOnly": self.server.readOnly, "idleMinutes": security.IDLE_SECONDS // 60,
                            "panels": list(PANELS), "csrf": self.gate.sessions.get(session, "")})
            return
        panel = PANELS.get(name)
        self.route(lambda: panel.data(self.server.store, query) if panel else None)

    def page(self, token: str) -> None:
        html = "text/html; charset=utf-8"
        if token:
            cookie = self.gate.useLaunchToken(token)
            if not cookie:
                self.send(401, LOCKED_PAGE.encode("utf-8"), html)
                return
            setCookie = ("Set-Cookie", self.gate.setCookie(cookie))
            if self.gate.crossSite(self.headers):
                # A redirect keeps the cross-site start and the Strict cookie would not go with it
                self.send(200, HOP_PAGE.encode("utf-8"), html, (setCookie,))
                return
            self.send(303, b"", "text/plain; charset=utf-8", (setCookie, ("Location", "/")))  # token leaves the URL
            return
        if not self.gate.session(self.headers):
            self.send(401, LOCKED_PAGE.encode("utf-8"), html)
            return
        self.gate.touch()
        self.send(200, (STATIC_DIR / PAGE).read_bytes(), html)

    def route(self, handler) -> None:
        try:
            result = handler()
        except PanelError as e:
            self.fail(e.status, e.code)
            return
        except NotAllowed:
            self.fail(403, "notAllowed")
            return
        except Exception as e:  # the page shows a short reason; nothing else leaves the process
            self.json(500, {"error": "serverError", "detail": f"{type(e).__name__}: {e}"[:300]})
            return
        if result is None:
            self.fail(404, "notFound")
        else:
            self.json(200, result)

    # --- POST ---
    def do_POST(self):
        body = self.readBody()
        if body is None:
            return
        why = self.gate.refuse(self.headers)
        if why:
            self.fail(403, why)
            return
        path = urllib.parse.urlsplit(self.path).path
        if self.headers.get("Origin") is None and self.gate.bearerOk(self.headers):  # the CLI
            if path == "/api/stop":
                self.json(200, {"stopping": True})
                self.server.stopSoon()
            elif path == "/api/launch":
                self.json(200, {"token": self.gate.newLaunchToken()})
            else:
                self.fail(404, "notFound")
            return
        session = self.gate.session(self.headers)
        if not session:
            self.fail(401, "noSession")
            return
        if self.headers.get("Origin") is None:
            self.fail(403, "noOrigin")
            return
        if self.headers.get("Content-Type", "").split(";")[0].strip().lower() != "application/json":
            self.fail(415, "notJson")
            return
        if not self.gate.csrfOk(session, self.headers):
            self.fail(403, "badCsrf")
            return
        try:
            data = json.loads(body.decode("utf-8") or "{}")
        except (UnicodeDecodeError, ValueError):
            data = None
        if not isinstance(data, dict):
            self.fail(400, "badBody")
            return
        self.gate.touch()
        if path == "/api/ping":
            self.json(200, {"ok": True})
            return
        if path == "/api/stop":
            self.json(200, {"stopping": True})
            self.server.stopSoon()
            return
        parts = path[len("/api/"):].split("/") if path.startswith("/api/") else []
        panel = PANELS.get(parts[0]) if len(parts) == 2 else None
        action = getattr(panel, "ACTIONS", {}).get(parts[1]) if panel else None
        if action is None:
            self.fail(404, "notFound")
            return
        if self.server.readOnly:
            self.fail(403, "readOnly")
            return
        self.route(lambda: action(self.server.store, data))
