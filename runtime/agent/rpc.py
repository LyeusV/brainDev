"""JSON-RPC over the input and output of a program, one message a line: Codex's app-server and Antigravity's ACP server."""

import json
import os
import subprocess
import threading

from agent.job import Failed, Job, end


class Rpc:
    """heard(method, params): its notifications, in order. asked(method, params) -> result: its questions, each in a thread of its own.
    sound(): it said something."""

    def __init__(self, proc: subprocess.Popen, heard, asked, version: bool, sound=lambda: None):
        self.sound = sound
        self.proc, self.heard, self.asked, self.version = proc, heard, asked, version
        self.lock, self.wake, self.answers, self.last, self.ended = threading.Lock(), threading.Condition(), {}, 0, False
        threading.Thread(target=self.read, daemon=True).start()

    def send(self, message: dict) -> None:
        with self.lock:
            try:
                self.proc.stdin.write((json.dumps({**({"jsonrpc": "2.0"} if self.version else {}), **message}) + "\n").encode("utf-8"))
                self.proc.stdin.flush()
            except (OSError, ValueError):
                pass  # it ended: call() sees that

    def read(self) -> None:
        for line in self.proc.stdout:
            self.sound()
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if not isinstance(m, dict):
                continue
            if "method" in m and "id" in m:
                threading.Thread(target=self.reply, args=(m,), daemon=True).start()
            elif "method" in m:
                try:
                    self.heard(m["method"], m.get("params") or {})
                except Exception:  # noqa: BLE001  one message of a newer version must not end the turn
                    pass
            else:
                with self.wake:
                    self.answers[m.get("id")] = m
                    self.wake.notify_all()
        with self.wake:
            self.ended = True
            self.wake.notify_all()

    def reply(self, m: dict) -> None:
        try:
            out = self.asked(m["method"], m.get("params") or {})
        except Exception:  # noqa: BLE001
            out = None
        self.send({"id": m["id"], "result": out} if out is not None else {"id": m["id"], "error": {"code": -32601, "message": "not supported"}})

    def notify(self, method: str, params: dict) -> None:
        self.send({"method": method, "params": params})

    def begin(self, method: str, params: dict) -> int:
        with self.lock:
            self.last += 1
            ident = self.last
        self.send({"id": ident, "method": method, "params": params})
        return ident

    def wait(self, ident: int, timeout: float | None = 60, stopped=lambda: False) -> dict | None:
        """The result; None when stopped() came first. Raises Failed."""
        left = timeout
        with self.wake:
            while ident not in self.answers:
                if stopped():
                    return None
                if self.ended or left is not None and left <= 0:
                    raise Failed("" if self.ended else "no answer from the agent")
                self.wake.wait(0.25)
                left = None if left is None else left - 0.25
            m = self.answers.pop(ident)
        if "error" in m:
            raise Failed(str((m["error"] or {}).get("message") or m["error"]))
        return m.get("result") if isinstance(m.get("result"), dict) else {}

    def call(self, method: str, params: dict, timeout: float | None = 60, stopped=lambda: False) -> dict | None:
        return self.wait(self.begin(method, params), timeout, stopped)


class Quiet:
    """Stands for a job where there is none: the lists of models and sessions."""

    def __init__(self, cwd: str):
        self.cwd = cwd

    def start(self, command: list[str]) -> subprocess.Popen:
        import sys  # noqa: PLC0415
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
        argv = [*command]
        return subprocess.Popen(argv, cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={**os.environ, "BRAIN_AGENT_JOB": "look"}, **kw)


def look(cwd: str, command: list[str], version: bool, run):
    """run(rpc) with a program that ends afterwards."""
    proc = Quiet(cwd).start(command)
    try:
        return run(Rpc(proc, lambda *_: None, lambda *_: None, version))
    finally:
        end(proc)


def guarded(job: Job, run) -> None:
    """run(); a program that ended says why itself."""
    try:
        run()
    except Failed as e:
        if not job.stopped.is_set():
            raise Failed(str(e) or job.said() or "the agent ended without an answer") from None
    finally:
        job.flush()
        end(job.proc)
