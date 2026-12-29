"""One turn of one session: a message of the user, the agent's program that works on it, what it says and asks. The three agents
(claude.py, codex.py, agy.py) have run(job), options() and past(); here is what they share."""

import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid

from agent import journal

PLAIN = re.compile(r"[A-Za-z0-9._:/\[\]-]{1,80}")  # a model, an effort, a mode: they become arguments of a command
FLUSH = 0.4  # seconds between two pieces of an answer
QUIET = 60  # seconds without a sign of the agent, no tool and no question open: the session says so
IMAGES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp"}
IMAGE_MAX = 5_000_000
REFUSED = "This routine may not use that, and nobody is there to ask. Go on without it."


class Failed(Exception):
    """The turn did not work; the text is for the user."""


class Job:
    """prompt, files (paths on this computer), meta: the session as journal.py keeps it, with model, effort and mode for this turn."""

    def __init__(self, book: journal.Journal, meta: dict, prompt: str, files: list[str]):
        self.book, self.id, self.prompt, self.files = book, meta["id"], prompt, files
        self.cwd, self.native = meta["cwd"], meta.get("native", "")
        self.device, self.turn, self.due = meta.get("device", ""), meta.get("turn", ""), False
        self.model, self.effort, self.mode = (meta.get(k) or "" for k in ("model", "effort", "mode"))
        self.stopped = threading.Event()
        self.answers, self.changed = {}, threading.Condition()
        self.open, self.always, self.over = {}, set(), False
        self.proc, self.text, self.flushed = None, {}, 0.0
        self.heard, self.tools, self.told = time.monotonic(), set(), False
        self.hand, self.handed, self.closing, self.held = None, {}, False, False
        self.into: list[str] = []  # messages on their way to hand(), in the order they were sent
        self.given = 0  # files for the chat
        self.lock = threading.RLock()
        self.limited: int | None = None  # its limit is used up: when it begins anew (0: it did not say)
        self.brain = meta["cwd"]  # the connector says which one it is
        self.rule, self.tooLong = None, False  # a routine (routines.py): what it may do; nobody answers a question
        self.begun = time.monotonic()
        self.give = lambda path: {"ok": False, "text": "Not possible here."}  # connector.give

    # --- what happens ---
    def add(self, t: str, **more) -> None:
        with self.lock:
            self.flush()
            self.book.add(self.id, t, **more)

    def piece(self, t: str, ident: str, add: str) -> None:
        """A piece of an answer (t: text or think); several quick ones become one entry."""
        if not add:
            return
        with self.lock:
            if self.text and (t, ident) not in self.text:
                self.flush()
            self.text[(t, ident)] = self.text.get((t, ident), "") + add
            if time.monotonic() - self.flushed > FLUSH:
                self.flush()
            elif not self.due:  # nothing may come after it for a while
                self.due, timer = True, threading.Timer(FLUSH, self.late)
                timer.daemon = True
                timer.start()

    def late(self) -> None:
        with self.lock:
            self.due = False
            self.flush()

    def flush(self) -> None:
        with self.lock:
            for (t, ident), text in self.text.items():
                for n in range(0, len(text), 60_000):
                    self.book.add(self.id, t, id=ident, add=text[n:n + 60_000])
            self.text, self.flushed = {}, time.monotonic()

    def sound(self) -> None:
        """Its program said something, whatever it was."""
        self.heard, self.told = time.monotonic(), False

    def silent(self) -> None:
        """Looked at every second: nothing for a while, and nothing that explains it. The user may wait on or have it done again."""
        if self.proc and not (self.told or self.open or self.tools or self.stopped.is_set()) and time.monotonic() - self.heard > QUIET:
            self.told = True
            self.add("quiet", seconds=QUIET)

    def tool(self, ident: str, name: str, title: str = "", data=None) -> None:
        self.tools.add(ident)
        self.add("tool", id=ident, name=name, title=journal.cut(title, 300), input=journal.cut(data if data is not None else ""))

    def toolEnd(self, ident: str, ok: bool, out="") -> None:
        self.tools.discard(ident)
        self.add("toolEnd", id=ident, ok=ok, out=journal.cut(out))

    def setNative(self, ident) -> None:
        if isinstance(ident, str) and ident and ident != self.native:
            self.native = ident
            self.book.set(self.id, native=ident)

    def really(self, model="", effort="") -> None:
        """What it works with, when it says so: also where the user chose nothing."""
        if now := {k: v for k, v in (("real", model), ("realEffort", effort)) if isinstance(v, str) and v}:
            self.book.set(self.id, **now)

    # --- a message for the agent while it works ---
    # hand(id, text, files) -> bool: its driver gives it on, False: too late. handed: {id: message} until the agent has it for sure (took);
    # closing: nothing more goes in. All under the lock.
    def took(self, ident: str) -> None:
        with self.lock:
            if self.handed.pop(ident, None) is not None:
                self.book.set(self.id, handed=[*self.handed.values()])

    def close(self) -> bool:
        """The turn is over; False: a message is on its way in, the agent goes on with that one."""
        with self.lock:
            self.closing = not self.handed
            return self.closing

    # --- questions: they wait until the user answers or stops ---
    def ask(self, what: str, **more) -> dict | None:
        """what: permission {tool, title, text, options: [{id, name, kind: allow|always|deny}]}, questions {questions}, plan {text}.
        Returns {option?, answers?, message?}; None: stopped."""
        if self.rule:
            self.add("note", text=f"Not allowed in this routine: {more.get('tool') or what}")
            return {"option": "deny", "message": REFUSED}
        ident = str(uuid.uuid4())
        with self.changed:
            if self.over:
                return None
            self.open[ident] = what
        self.book.set(self.id, state="asks")
        self.add("ask", id=ident, what=what, **more)
        with self.changed:
            while ident not in self.answers and not self.stopped.is_set() and not self.over:
                self.changed.wait(1)
            out = self.answers.pop(ident, None)
            if out is None:
                self.add("answered", id=ident, by="", say="stopped")
            del self.open[ident]
            if not self.open and not self.stopped.is_set() and not self.over:
                self.book.set(self.id, state="running")
            self.changed.notify_all()
        return out

    def finish(self) -> None:
        """The agent is gone: nobody waits for its questions any more."""
        end = time.monotonic() + 5
        with self.changed:
            self.over = True
            self.changed.notify_all()
            while self.open and time.monotonic() < end:
                self.changed.wait(0.2)

    def answer(self, ident: str, out: dict, by: str, say: str) -> bool:
        with self.changed:
            if ident not in self.open or ident in self.answers:
                return False
            self.add("answered", id=ident, by=by, say=say)
            self.answers[ident] = out
            self.changed.notify_all()
            return True

    # --- the program ---
    def start(self, command: list[str]) -> subprocess.Popen:
        """The agent's own command in the session's folder. BRAIN_AGENT_JOB: brain's hooks there tell nothing themselves (notify/hook.py)."""
        kw = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {"start_new_session": True}
        argv = [*command]
        self.proc = subprocess.Popen(argv, cwd=self.cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env={**clean(self.id), **({"BRAIN_ROUTINE": "1"} if self.rule else {})}, **kw)
        self.errors, self.heard = b"", time.monotonic()

        def drain(pipe) -> None:
            for line in pipe:
                self.errors = (self.errors + line)[-4000:]
        threading.Thread(target=drain, args=(self.proc.stderr,), daemon=True).start()
        if self.stopped.is_set():
            self.kill()
        return self.proc

    def said(self) -> str:
        return self.errors.decode("utf-8", "replace").strip()[-600:]

    def stop(self) -> None:
        self.stopped.set()
        with self.changed:
            self.changed.notify_all()

    def kill(self) -> None:
        end(self.proc)


KEEP = {"CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_GIT_BASH_PATH", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"}


def clean(ident: str) -> dict:
    """The environment for an agent: without what an agent around this program put there."""
    return {**{k: v for k, v in os.environ.items() if not (k.startswith(("CLAUDECODE", "CLAUDE_CODE_", "CLAUDE_PID", "CLAUDE_JOB")) and k not in KEEP)}, "BRAIN_AGENT_JOB": ident}


def end(proc) -> None:
    """Ends a program with everything it started."""
    if proc is None or proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        for sig, wait in ((signal.SIGINT, 4), (signal.SIGTERM, 3), (signal.SIGKILL, 0)):
            try:
                os.killpg(proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                break
            try:
                proc.wait(wait)
                break
            except subprocess.TimeoutExpired:
                continue
    try:
        proc.wait(5)
    except subprocess.TimeoutExpired:
        proc.kill()


def find(name: str) -> str:
    """The user's own command. A service has a short PATH: also the usual places for programs of a user."""
    home = os.path.expanduser("~")
    more = [os.path.join(home, ".local", "bin"), os.path.join(home, ".npm-global", "bin"), os.path.join(home, "bin"), "/usr/local/bin", "/opt/homebrew/bin"]
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(more)) or ""


def picture(path: str) -> str:
    """The media type of a picture that can be sent as one; "" for other files."""
    kind = IMAGES.get(os.path.splitext(path)[1].lower(), "")
    return kind if kind and os.path.getsize(path) <= IMAGE_MAX else ""


def withFiles(prompt: str, files: list[str]) -> str:
    return prompt if not files else f"{prompt}\n\nAttached files:\n" + "\n".join(files)
