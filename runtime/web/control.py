"""`brain web`: start the server and open the browser, --status, --stop.

State (K6, disposable): %LOCALAPPDATA%\\brain\\web\\<brain key>\\running.json (port, pid, CLI token) and one
launch file (a local html page that forwards to the one-time link, so the link is never on a command line).
The server runs in the terminal that started it; Ctrl+C, `brain web --stop`, the page's Stop button or
IDLE_SECONDS without use stop it.
"""

import hashlib
import hmac
import html
import http.client
import json
import os
import secrets
import sys
import threading
import time
import webbrowser
from pathlib import Path

from core import fsUtil, paths
from web import security
from web.panels import overview
from web.server import WebServer
from web.store import Store

PORTS = tuple(range(7373, 7394))
RUNNING = "running.json"
LAUNCH_PREFIX = "open-"
SESSION_VARIABLES = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "CODEX_SESSION_ID", "CODEX_THREAD_ID",
                     "ANTIGRAVITY_CONVERSATION_ID")


class WebError(Exception):
    pass


def stateDir(brain: Path) -> Path:
    key = hashlib.sha1(str(Path(brain).resolve()).lower().encode("utf-8")).hexdigest()[:12]
    return paths.DATA_DIR / "web" / key


# --- running.json ---
def readRunning(state: Path) -> dict | None:
    try:
        data = json.loads((state / RUNNING).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or type(data.get("port")) is not int or not isinstance(data.get("token"), str):
        return None
    return data


def writeRunning(state: Path, server: WebServer) -> None:
    data = {"port": server.port, "pid": os.getpid(), "token": server.gate.token, "readOnly": server.readOnly,
            "brain": str(server.store.brain), "started": time.strftime("%Y-%m-%d %H:%M")}
    fsUtil.atomicWrite(state / RUNNING, json.dumps(data))


def clearRunning(state: Path, token: str | None = None) -> None:
    current = readRunning(state)
    if token is not None and (current is None or not security.same(current["token"], token)):
        return  # another server's record
    (state / RUNNING).unlink(missing_ok=True)


# --- launch file ---
def clearLaunchFiles(state: Path) -> None:
    for f in state.glob(f"{LAUNCH_PREFIX}*.html"):
        f.unlink(missing_ok=True)


def writeLaunchFile(state: Path, url: str) -> str:
    clearLaunchFiles(state)
    state.mkdir(parents=True, exist_ok=True)
    target = html.escape(url, quote=True)
    page = ("<!DOCTYPE html>\n<html><head><meta charset=\"utf-8\"><meta name=\"referrer\" content=\"no-referrer\">"
            f"<meta http-equiv=\"refresh\" content=\"0;url={target}\"><title>LyeusV brain</title></head>"
            f"<body><p><a href=\"{target}\" rel=\"noreferrer\">LyeusV brain</a></p></body></html>\n")
    path = state / f"{LAUNCH_PREFIX}{secrets.token_hex(8)}.html"
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as f:
        f.write(page.encode("utf-8"))
    return path.resolve().as_uri()


# --- talking to a running server ---
def request(running: dict, method: str, path: str, bearer: bool = True, timeout: float = 2.0):
    conn = http.client.HTTPConnection(security.HOST, running["port"], timeout=timeout)
    try:
        headers = {"Host": f"127.0.0.1:{running['port']}"}
        if bearer:
            headers["Authorization"] = "Bearer " + running["token"]
        body = None
        if method == "POST":
            body = b"{}"
            headers.update({"Content-Type": "application/json", "Content-Length": "2"})
        conn.request(method, path, body=body, headers=headers)
        r = conn.getresponse()
        return r.status, r.read()
    finally:
        conn.close()


def state(running: dict | None) -> str:
    """running: the listener proves it holds the record's token; busy: it does not answer in time; dead: else."""
    if not running:
        return "dead"
    nonce = secrets.token_urlsafe(24)
    try:
        status, body = request(running, "GET", "/api/proof?n=" + nonce, bearer=False)
    except (TimeoutError, ConnectionResetError, ConnectionAbortedError):
        return "busy"
    except (OSError, http.client.HTTPException):
        return "dead"
    try:
        answer = json.loads(body).get("proof") if status == 200 else None
    except (ValueError, AttributeError):
        answer = None
    ok = isinstance(answer, str) and hmac.compare_digest(answer, security.proof(running["token"], nonce))
    return "running" if ok else "dead"


def launchUrl(running: dict) -> str:
    status, body = request(running, "POST", "/api/launch")
    token = json.loads(body).get("token") if status == 200 else None
    if not isinstance(token, str) or not token:
        raise WebError("the running server gave no launch link")
    return f"http://127.0.0.1:{running['port']}/?token={token}"


# --- commands ---
def bind(store: Store, port: int | None, readOnly: bool) -> WebServer:
    version = overview.version(store)
    last = None
    for candidate in ((port,) if port else PORTS + (0,)):
        try:
            return WebServer(candidate, store, readOnly, version)
        except OSError as e:
            last = e
    raise WebError(f"port {port} is in use" if port else "no free port") from last


def openUrl(stateFolder: Path, url: str, browser: bool) -> None:
    if browser:
        webbrowser.open(writeLaunchFile(stateFolder, url))
        print("Opening in the browser (one-time link, not shown).")
    else:
        print(f"Open this one-time link in the browser (do not share it):\n  {url}")


def serve(brain: Path, port: int | None = None, readOnly: bool = False, browser: bool = True) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # lines show at once, also when redirected to a file
    folder = stateDir(brain)
    running = readRunning(folder)
    current = state(running)
    if current == "busy":
        raise WebError(f"the web view on port {running['port']} is busy; try again or stop it with Ctrl+C")
    if current == "running":
        if readOnly and not running.get("readOnly"):
            raise WebError("a web view with writes is running; stop it first: brain web --stop")
        print(f"brain web is running already: http://127.0.0.1:{running['port']}/")
        openUrl(folder, launchUrl(running), browser)
        return 0
    for name in SESSION_VARIABLES:  # page writes are the user's, not an agent session's
        os.environ.pop(name, None)
    server = bind(Store(brain), port, readOnly)
    try:
        writeRunning(folder, server)
        print(f"brain web: http://127.0.0.1:{server.port}/ (this computer only)"
              + (" read-only" if readOnly else ""))
        openUrl(folder, f"http://127.0.0.1:{server.port}/?token={server.gate.launchToken}", browser)
        print(f"Stops after {security.IDLE_SECONDS // 60} minutes without use; stop now: Ctrl+C or brain web --stop")
    except BaseException:
        server.server_close()
        clearRunning(folder, server.gate.token)
        clearLaunchFiles(folder)
        raise
    stopped = threading.Event()

    def watchdog():
        while not stopped.wait(15):
            if server.gate.idle():
                server.shutdown()
                return
    threading.Thread(target=watchdog, daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stopped.set()
        server.server_close()
        clearRunning(folder, server.gate.token)
        clearLaunchFiles(folder)
        removeEmpty(folder)
    print("brain web stopped.")
    return 0


def removeEmpty(folder: Path) -> None:
    """No residue: drop the state folder (and web/) when nothing is left in it."""
    for d in (folder, folder.parent):
        try:
            d.rmdir()
        except OSError:
            return


def status(brain: Path) -> int:
    folder = stateDir(brain)
    running = readRunning(folder)
    current = state(running)
    if current == "running":
        print(f"running: http://127.0.0.1:{running['port']}/" + (" (read-only)" if running.get("readOnly") else "")
              + f", since {running.get('started', '?')}")
    elif current == "busy":
        print(f"busy: port {running['port']}")
    else:
        if running:
            clearRunning(folder, running["token"])
            removeEmpty(folder)
        print("not running")
    return 0


def stop(brain: Path) -> int:
    folder = stateDir(brain)
    running = readRunning(folder)
    current = state(running)
    if current == "busy":
        print(f"busy: port {running['port']}; stop it with Ctrl+C in its terminal")
        return 1
    if current == "dead":
        if running:
            clearRunning(folder, running["token"])
            removeEmpty(folder)
        print("not running")
        return 0
    try:
        request(running, "POST", "/api/stop")
    except (OSError, http.client.HTTPException):
        pass
    end = time.monotonic() + 5
    while time.monotonic() < end:
        record = readRunning(folder)
        if record is None or not security.same(record["token"], running["token"]):  # the server removed it
            removeEmpty(folder)
            print("stopped")
            return 0
        time.sleep(0.1)
    if state(running) == "dead":  # it stopped without removing its record
        clearRunning(folder, running["token"])
        removeEmpty(folder)
        print("stopped")
        return 0
    print(f"could not stop it (port {running['port']}); use Ctrl+C in its terminal")
    return 1


def run(brain: Path, port: int | None, readOnly: bool, browser: bool, showStatus: bool, doStop: bool) -> int:
    try:
        if showStatus:
            return status(brain)
        if doStop:
            return stop(brain)
        if port is not None and not 1024 <= port <= 65535:
            raise WebError("--port must be 1024-65535")
        return serve(brain, port, readOnly, browser)
    except WebError as e:
        print(f"error: {e}")
        return 1
