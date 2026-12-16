"""Run the web app with uvicorn. `brain web` starts this with the web venv's Python (web/venv.py); the server
container runs it directly: python -I .brain/web/serve.py --brain /brain --server --host 0.0.0.0 --port 7373

Local: 127.0.0.1, first free port of control.PORTS, running.json + one-time launch link, stops after
security.IDLE_SECONDS without use, Ctrl+C, the page's Stop or `brain web --stop`.
Server: the given host/port, Cloudflare Access (access.py), never stops by itself.
"""

import argparse
import os
import socket
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # runtime folder; also under python -I

from web import control, security  # noqa: E402
from web.app import Web, create  # noqa: E402
from web.panels import overview  # noqa: E402
from web.store import Store  # noqa: E402


def bindSocket(host: str, port: int | None) -> socket.socket:
    last = None
    for candidate in ((port,) if port else control.PORTS + (0,)):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            s.setsockopt(socket.SOL_SOCKET, getattr(socket, "SO_EXCLUSIVEADDRUSE", 0xFFFFFFFB), 1)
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
    import uvicorn  # noqa: PLC0415 (in the web venv)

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
    server = uvicorn.Server(uvicorn.Config(create(web), log_level="warning", access_log=False, lifespan="off",
                                           server_header=False, date_header=False))
    web.onStop = lambda: setattr(server, "should_exit", True)
    folder = control.stateDir(brain)
    stopped = threading.Event()
    try:
        control.writeRunning(folder, port, gate.token, args.readOnly, brain)
        if args.server:
            print(f"brain web (server): http://{args.host}:{port}/ for https://{access.host} (Cloudflare Access)")
        else:
            print(f"brain web: http://127.0.0.1:{port}/ (this computer only)" + (" read-only" if args.readOnly else ""))
            control.openUrl(folder, f"http://127.0.0.1:{port}/?token={gate.launchToken}", not args.noBrowser)
            print(f"Stops after {security.IDLE_SECONDS // 60} minutes without use; stop now: Ctrl+C or brain web --stop")

            def watchdog():
                while not stopped.wait(15):
                    if gate.idle():
                        server.should_exit = True
                        return
            threading.Thread(target=watchdog, daemon=True).start()
        server.run(sockets=[sock])
    except KeyboardInterrupt:
        pass
    finally:
        stopped.set()
        sock.close()
        control.clearRunning(folder, gate.token)
        control.clearLaunchFiles(folder)
        control.removeEmpty(folder)
    print("brain web stopped.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except control.WebError as e:
        print(f"error: {e}")
        sys.exit(1)
