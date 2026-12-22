"""Who may use the web server: this computer's browser only, through one launch link.

- The server listens on 127.0.0.1 only. Host must name this listener (DNS rebinding); Origin, when sent, too;
  Sec-Fetch-Site must be same-origin or none, except for the top-level load of the launch link.
- The launch link carries a one-time token. Using it gives an HttpOnly SameSite=Strict session cookie;
  the token is spent (a new `brain web` makes a new one).
- Every POST from the page carries the session's CSRF token (X-Brain-CSRF) and is JSON.
- The `brain web --status/--stop` CLI talks to the server with a bearer token from running.json, after the
  server proved (HMAC of a fresh nonce) that it holds that token, so the token never goes to another program.
"""

import hashlib
import hmac
import secrets
import threading
import time

HOST = "127.0.0.1"
IDLE_SECONDS = 30 * 60
MAX_SESSIONS = 16
PROOF_LABEL = b"brain-web-proof\0"
CSRF_HEADER = "X-Brain-CSRF"
HEADERS = (
    ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                                "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; "
                                "frame-ancestors 'none'"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cache-Control", "no-store"),
)


def same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def proof(token: str, nonce: str) -> str:
    """What only the holder of the token can answer to a fresh nonce."""
    return hmac.new(token.encode("utf-8"), PROOF_LABEL + nonce.encode("utf-8"), hashlib.sha256).hexdigest()


class Gate:
    """Tokens and sessions of one server (used by many threads: a launch token is spent once)."""

    def __init__(self, port: int, token: str | None = None, clock=time.monotonic):
        self.port = port
        self.token = token or secrets.token_urlsafe(32)  # CLI bearer (running.json)
        self.launchToken: str | None = secrets.token_urlsafe(32)
        self.sessions: dict[str, str] = {}  # cookie -> csrf
        self.clock = clock
        self.lastUse = clock()
        self.spending = threading.Lock()

    # --- names and addresses ---
    @property
    def cookieName(self) -> str:
        return f"brainWeb{self.port}"

    def authorities(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    # --- request checks (headers: a mapping with get/get_all, as http.server gives) ---
    def hostOk(self, headers) -> bool:
        hosts = headers.get_all("Host") or []
        return len(hosts) == 1 and hosts[0].strip().lower() in self.authorities()

    def originOk(self, headers) -> bool:
        origin = headers.get("Origin")
        return origin is None or origin.strip().lower() in {"http://" + a for a in self.authorities()}

    @staticmethod
    def crossSite(headers) -> bool:
        site = headers.get("Sec-Fetch-Site")
        return site is not None and site.strip().lower() not in ("same-origin", "none")

    @staticmethod
    def launchNavigation(headers, path: str, query: dict) -> bool:
        """The top-level page load of the launch link (it comes from a local file, so it is cross-site)."""
        return (path == "/" and "token" in query
                and (headers.get("Sec-Fetch-Mode") or "").strip().lower() == "navigate"
                and (headers.get("Sec-Fetch-Dest") or "").strip().lower() == "document")

    def refuse(self, headers, launch: bool = False) -> str | None:
        """Why a request must be refused (403), or None."""
        if not self.hostOk(headers):
            return "wrongHost"
        if not self.originOk(headers):
            return "otherSite"
        if self.crossSite(headers) and not launch:
            return "otherSite"
        return None

    # --- tokens and sessions ---
    def bearerOk(self, headers) -> bool:
        value = headers.get("Authorization") or ""
        return value.startswith("Bearer ") and same(value[7:], self.token)

    def newLaunchToken(self) -> str:
        self.launchToken = secrets.token_urlsafe(32)
        return self.launchToken

    def useLaunchToken(self, token: str) -> str | None:
        """A new session cookie if token is the current launch token (it is spent), else None."""
        with self.spending:
            if not token or not self.launchToken or not same(token, self.launchToken):
                return None
            self.launchToken = None
        while len(self.sessions) >= MAX_SESSIONS:
            self.sessions.pop(next(iter(self.sessions)))
        cookie = secrets.token_urlsafe(32)
        self.sessions[cookie] = secrets.token_urlsafe(32)
        self.touch()
        return cookie

    def session(self, headers) -> str | None:
        for header in headers.get_all("Cookie") or []:
            for part in header.split(";"):
                key, _, value = part.strip().partition("=")
                if key == self.cookieName and value:
                    for known in list(self.sessions):
                        if same(known, value):
                            return known
        return None

    def csrfOk(self, session: str, headers) -> bool:
        return same(headers.get(CSRF_HEADER) or "", self.sessions.get(session, "\0"))

    def setCookie(self, cookie: str) -> str:
        return f"{self.cookieName}={cookie}; HttpOnly; SameSite=Strict; Path=/"

    # --- idle stop ---
    def touch(self) -> None:
        self.lastUse = self.clock()

    def idle(self) -> bool:
        return self.clock() - self.lastUse > IDLE_SECONDS
