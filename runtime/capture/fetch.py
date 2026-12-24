"""A web page for link capture (its title), from the public internet only.

Every connection is checked against the address it really goes to, so a redirect, a name that resolves to this
computer or the home network, or an odd spelling of 127.0.0.1 gets nothing. One deadline holds for the whole fetch:
a server that drips bytes cannot keep a capture waiting.
"""

import http.client
import ipaddress
import socket
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

from core import programs

USER_AGENT = "Mozilla/5.0 (brain capture)"
TIMEOUT = 5  # seconds for one step (connect, one read)
TOTAL = 10  # seconds for the whole fetch, redirects included
HOPS = 5
NAT64 = ipaddress.ip_network("64:ff9b::/96")
TEXT_TYPES = ("text/", "application/json", "application/xml", "application/xhtml+xml")


class Blocked(OSError):
    """The address is this computer or a private network."""


def publicIp(text: str) -> bool:
    ip = ipaddress.ip_address(text.split("%")[0])
    if ip.version == 6:  # an IPv4 address carried inside an IPv6 one counts as that address
        inner = ip.ipv4_mapped or ip.sixtofour or (ip.teredo[1] if ip.teredo else None)
        if not inner and ip in NAT64:
            inner = ipaddress.ip_address(int(ip) & 0xffffffff)
        ip = inner or ip
    return ip.is_global and not ip.is_multicast


def addresses(host: str, port: int) -> list[str]:
    """The host's IP addresses; Blocked when any of them is not public."""
    found = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not found or not all(publicIp(ip) for ip in found):
        raise Blocked(f"not a public address: {host}")
    return found


def proxied(url: str) -> bool:
    p = urlsplit(url)
    return p.scheme in urllib.request.getproxies() and not urllib.request.proxy_bypass(p.hostname or "")


class Guard:
    """The connections of one fetch: checked when made, all cut when the time is up."""

    def __init__(self, total: float, viaProxy: bool):
        self.end = time.monotonic() + total
        self.viaProxy = viaProxy  # the connection goes to the user's proxy, which may well be local
        self.socks: list[socket.socket] = []

    def left(self) -> float:
        left = self.end - time.monotonic()
        if left <= 0:
            raise TimeoutError("the page took too long")
        return left

    def connect(self, address, timeout=None, source_address=None):
        host, port = address
        error = None
        for target in [host] if self.viaProxy else addresses(host, port):
            try:
                sock = socket.create_connection((target, port), min(TIMEOUT, self.left()), source_address)
            except OSError as e:
                error = e
                continue
            self.socks.append(sock.dup())  # TLS takes over the socket object; the copy can still cut the connection
            return sock
        raise error or OSError("no address")

    def cut(self) -> None:
        for sock in self.socks:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def close(self) -> None:
        for sock in self.socks:
            sock.close()


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if proxied(newurl):  # the proxy connects: check the name here
            addresses(urlsplit(newurl).hostname or "", urlsplit(newurl).port or 80)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def opener(guard: Guard) -> urllib.request.OpenerDirector:
    """http and https only (no ftp or file handler), through the guard's connections."""
    class Http(http.client.HTTPConnection):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._create_connection = guard.connect

    class Https(http.client.HTTPSConnection):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._create_connection = guard.connect

    class HttpHandler(urllib.request.HTTPHandler):
        def http_open(self, req):
            return self.do_open(Http, req)

    class HttpsHandler(urllib.request.HTTPSHandler):
        def https_open(self, req):
            return self.do_open(Https, req, context=ssl.create_default_context())

    out = urllib.request.OpenerDirector()
    for handler in (urllib.request.ProxyHandler(), HttpHandler(), HttpsHandler(), Redirects(),
                    urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor(),
                    urllib.request.UnknownHandler()):
        out.add_handler(handler)
    return out


def download(url: str, limit: int) -> tuple[bytes, str, str]:
    """(the first limit bytes, content type, charset) through urllib."""
    guard = Guard(TOTAL, proxied(url))
    timer = threading.Timer(TOTAL, guard.cut)
    timer.daemon = True
    timer.start()
    try:
        if guard.viaProxy:
            addresses(urlsplit(url).hostname or "", urlsplit(url).port or 80)
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with opener(guard).open(request, timeout=TIMEOUT) as r:
            data = b""
            while len(data) < limit and time.monotonic() < guard.end:
                chunk = r.read1(min(65536, limit - len(data)))
                if not chunk:
                    break
                data += chunk
            return data, r.headers.get_content_type(), r.headers.get_content_charset() or "utf-8"
    finally:
        timer.cancel()
        guard.close()


def curl(url: str, limit: int) -> tuple[bytes, str, str] | None:
    """The same through curl, certificate still checked; None when curl is missing or fails. Redirects are followed
    here, one hop at a time, and curl is told the checked address."""
    exe = programs.which("curl")
    if not exe:
        return None
    end = time.monotonic() + TOTAL
    for _ in range(HOPS):
        p, left = urlsplit(url), end - time.monotonic()
        if p.scheme not in ("http", "https") or left <= 0:
            return None
        port = p.port or (443 if p.scheme == "https" else 80)
        ips = ",".join(f"[{ip}]" if ":" in ip else ip for ip in dict.fromkeys(addresses(p.hostname or "", port)))
        args = [exe, "-sS", "--proto", "=http,https", "--max-time", f"{left:.0f}" if left >= 1 else "1",
                "--max-filesize", str(10 * limit), "--resolve", f"{p.hostname}:{port}:{ips}",
                "-A", USER_AGENT, "-w", "\n%{http_code}\n%{content_type}\n%{redirect_url}", "--url", url]
        r = subprocess.run(args, capture_output=True, timeout=left + 2,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        parts = r.stdout.rsplit(b"\n", 3) if r.returncode == 0 else []
        if len(parts) != 4:
            return None
        body, status, kind, location = parts
        if status.startswith(b"3") and location:
            url = urljoin(url, location.decode("utf-8", "replace"))
            continue
        if not status.startswith(b"2") or not body:
            return None
        kind = kind.decode("ascii", "replace")
        charset = kind.partition("charset=")[2].strip() or "utf-8"
        return body[:limit], kind.partition(";")[0].strip().lower() or "text/html", charset
    return None


def fetch(url: str, limit: int = 300_000) -> tuple[str | None, str]:
    """(page text, "") for a web page, (None, content type) for a file (PDF, picture ...), (None, "") when the page
    cannot be had. Never raises."""
    try:
        try:
            got = download(url, limit)
        except urllib.error.URLError as e:
            # A site that sends an incomplete certificate chain: Python's store cannot verify it, curl
            # (Windows: the system store, which fetches missing intermediates) can. Still verified.
            got = curl(url, limit) if isinstance(e.reason, ssl.SSLCertVerificationError) else None
        if not got:
            return None, ""
        data, kind, charset = got
        if not kind.startswith(TEXT_TYPES):
            return None, kind
        return data.decode(charset, "replace"), ""
    except Exception:
        return None, ""
