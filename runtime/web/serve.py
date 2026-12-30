"""Run the web app (standard library: ThreadingHTTPServer, a thread per connection). `brain web` starts this with
the same Python; the server container runs it directly:
python -I .brain/web/serve.py --brain /brain --server --host 0.0.0.0 --port 7373

Local: 127.0.0.1, first free port of control.PORTS, running.json + one-time launch link, stops after
security.IDLE_SECONDS without use, Ctrl+C, the page's Stop or `brain web --stop`.
Server: the given host/port, Cloudflare Access (access.py), never stops by itself; when new code arrives (sync, an update)
it starts itself again with it (newCode, restart).
"""

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I

from core import features, hookSafe, lock  # noqa: E402
from install import update  # noqa: E402
from tasks import repeats  # noqa: E402
from web import control, security  # noqa: E402
from web.app import Request, Web, maxBody  # noqa: E402
from web.panels import overview  # noqa: E402
from web.store import Store  # noqa: E402

CODE_CHECK = 15  # seconds between two looks at .brain/version.txt (server mode)
CLOCK = 20  # seconds between two looks at the time
MAX_DROP = 200 * 1024 * 1024
SENT = 1024 * 1024  # bytes of a file read at once
TIMEOUT = 60  # seconds a connection may stay silent (keep-alive, slow clients)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"  # keep-alive: the page's many small requests reuse connections
    server_version = sys_version = ""
    timeout = TIMEOUT
    web: Web = None  # set by makeServer

    def log_message(self, format, *args):  # noqa: A002 (http.server's name)
        pass  # nothing about requests is written anywhere

    def answer(self, method: str) -> None:
        body = None  # the app checks the length
        length = self.headers.get("content-length") or ""
        if method == "POST" and length.isdecimal() and int(length) <= maxBody(self.path) and not self.headers.get("transfer-encoding"):
            body = self.rfile.read(int(length))
        request = Request(method, self.path, self.headers, (lambda n: body) if body is not None else None)
        with BUSY:
            BUSY.count += 1
        try:
            self.reply(method, request)
            if method == "POST" and body is None and length.isdecimal():
                self.drop(int(length))
        finally:
            with BUSY:
                BUSY.count -= 1

    def drop(self, size: int) -> None:
        """A body that is too big, read and thrown away: closing before the browser has sent it would cost it the answer (it
        would take the refusal for no connection, and send it again and again)."""
        self.wfile.flush()
        self.connection.settimeout(5)
        left = min(size, MAX_DROP)
        try:
            while left > 0 and (piece := self.rfile.read(min(left, 65536))):
                left -= len(piece)
        except OSError:
            pass

    def reply(self, method: str, request: Request) -> None:
        r = self.web.handle(request)
        self.send_response_only(r.status)
        for k, v in r.headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(r.size if r.file else len(r.body)))
        unread = method != "POST" and (self.headers.get("content-length", "0") != "0" or self.headers.get("transfer-encoding"))
        if unread or method == "POST" and r.status >= 400:
            self.close_connection = True  # an unread body must not be taken for the next request
            self.send_header("Connection", "close")
        self.end_headers()
        if method == "HEAD":
            return
        if not r.file:
            self.wfile.write(r.body)
        elif not self.stream(r.file, r.start, r.size):
            self.close_connection = True  # less than was promised: the browser sees that it was cut off

    def stream(self, path: Path, at: int, left: int) -> bool:
        """The file is open only while a piece is read: a player that waits must not keep it from being moved or synced. False: it
        is another one now, or gone."""
        first = None
        while left > 0:
            try:
                with open(path, "rb") as f:
                    st = os.fstat(f.fileno())
                    f.seek(at)
                    data = f.read(min(left, SENT))
            except OSError:
                return False
            first = first or (st.st_size, st.st_mtime_ns)
            if not data or first != (st.st_size, st.st_mtime_ns):
                return False
            self.wfile.write(data)
            at, left = at + len(data), left - len(data)
        return True

    def do_GET(self):  # noqa: N802 (http.server's names)
        self.answer("GET")

    def do_HEAD(self):  # noqa: N802
        self.answer("HEAD")

    def do_POST(self):  # noqa: N802
        self.answer("POST")


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # a dropped connection is not worth a traceback in the terminal


class Busy:
    """How many requests are being answered: a restart waits for them (a save, "Sync now")."""
    def __init__(self):
        self.count, self.lock = 0, threading.Lock()

    def __enter__(self):
        self.lock.acquire()

    def __exit__(self, *exc):
        self.lock.release()

    def wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while self.count and time.monotonic() < end:
            time.sleep(0.1)


BUSY = Busy()


def newCode(brain: Path, stop: threading.Event, every: float = CODE_CHECK) -> bool:
    """Waits until .brain/version.txt is another one than now and stays so for one more look (all files of the update are
    there then); False when stop came first. A file that cannot be read right now is no new code."""
    from sync import service  # noqa: PLC0415
    first = seen = service.version(brain)
    while not stop.wait(every):
        now = service.version(brain)
        if not now:
            continue
        if not first:
            first = now
        elif now != first and now == seen:
            return True
        seen = now
    return False


def restart() -> int:
    """This program again, with the code that is there now (in a container: the same process, so it keeps running)."""
    if os.name == "nt":
        return subprocess.call([*sys.orig_argv])
    os.execv(sys.executable, sys.orig_argv)


def makeServer(web: Web, sock: socket.socket) -> Server:
    handler = type("BoundHandler", (Handler,), {"web": web})
    server = Server(sock.getsockname(), handler, bind_and_activate=False)
    server.socket.close()
    server.socket = sock
    return server


def bindSocket(host: str, port: int | None) -> socket.socket:
    last = None
    for candidate in ((port,) if port else control.PORTS + (0,)):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", 0xFFFFFFFB), 1)
        else:  # started again: connections closed a moment ago still hold the port (never a second listener)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, candidate))
            s.listen(64)
            s.set_inheritable(True)
            return s
        except OSError as e:
            s.close()
            last = e
    raise control.WebError(f"port {port} is in use" if port else "no free port") from last


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True, encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--brain", type=Path, required=True)
    p.add_argument("--port", type=int)
    p.add_argument("--readOnly", action="store_true")
    p.add_argument("--noBrowser", action="store_true")
    p.add_argument("--server", action="store_true", help="behind Cloudflare Access (env BRAIN_WEB_*)")
    p.add_argument("--host", default=security.HOST)
    args = p.parse_args()
    from undo import journal  # noqa: PLC0415
    journal.WRITER = "web"  # page writes: one undo session per day (brain undo <YYYYMMDD>)
    brain = args.brain.resolve()
    store = Store(brain)
    access = None
    if args.server:
        from web.access import Access  # noqa: PLC0415
        access = Access.fromEnv()
    elif args.host != security.HOST:
        raise control.WebError("only --server may listen on another address than 127.0.0.1")
    sock = bindSocket(args.host, args.port or (7373 if args.server else None))
    port = sock.getsockname()[1]
    gate = security.Gate(port)
    web = Web(store, overview.version(store), args.readOnly, gate, access, port)
    server = makeServer(web, sock)
    web.onStop = lambda: threading.Thread(target=server.shutdown, daemon=True).start()
    folder = control.stateDir(brain)
    stopped = threading.Event()
    newer = False

    def again():  # what comes again today, into its plan; a new version
        update.lookAhead()
        if not args.readOnly:
            try:
                repeats.bring(brain)
            except (OSError, ValueError, lock.Busy) as e:
                hookSafe.record("web.repeats", e)
    try:
        again()
        control.writeRunning(folder, port, gate.token, args.readOnly, brain)
        if args.server:
            if access.odd:  # never the value: it may be a secret
                print(f"warning: BRAIN_WEB_SERVICES: {access.odd} of its entries is no Client ID (these end in .access). Was the secret written there? Nobody gets in with it: "
                      "put the Client ID there, and make a new secret at Cloudflare")
            print(f"brain web (server): http://{args.host}:{port}/ for https://{access.host} (Cloudflare Access)")

            def codeWatch():
                nonlocal newer
                if newCode(brain, stopped):
                    newer = True
                    server.shutdown()
            threading.Thread(target=codeWatch, daemon=True).start()

            def clock():  # what a switched-on part does by the time (reminders)
                while not stopped.wait(CLOCK):
                    again()
                    features.call(brain, "panel", "minute")
                    features.call(brain, "notify", "minute")
                    features.dropUnused(brain)
            threading.Thread(target=clock, daemon=True).start()
        else:
            print(f"brain web: http://127.0.0.1:{port}/ (this computer only)" + (" read-only" if args.readOnly else ""))
            control.openUrl(folder, f"http://127.0.0.1:{port}/?token={gate.launchToken}", not args.noBrowser, brain)
            print(f"Stops after {security.IDLE_SECONDS // 60} minutes without use; stop now: Ctrl+C or brain web --stop")

            def watchdog():
                while not stopped.wait(15):
                    again()
                    if gate.idle():
                        server.shutdown()
                        return
            threading.Thread(target=watchdog, daemon=True).start()
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stopped.set()
        sock.close()
        control.clearRunning(folder, gate.token)
        control.clearLaunchFiles(folder)
        control.removeEmpty(folder)
    if newer:
        print("brain web: new code, starting again")
        BUSY.wait(60)
        return restart()
    print("brain web stopped.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except control.WebError as e:
        print(f"error: {e}")
        sys.exit(1)
