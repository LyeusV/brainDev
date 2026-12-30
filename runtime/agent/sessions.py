"""brain sessions: the sessions of all agents of this computer in one list, whatever folder they were made in; the chosen one opens in its
own program and folder. It asks each agent for its list, and takes the names given on the web page from the journal. One that works on a
message of the page is opened when it is done, or its work is stopped first: two programs in one session would spoil it."""

import os
import signal
import subprocess
import sys
import threading
import time
import unicodedata
from pathlib import Path

from agent import connector, journal, service
from agent.job import PLAIN, Failed
from core import fsUtil, hookSafe

ALL = 5000
LIFE = 40  # seconds an agent may take for its list
STOPS = 30  # seconds the connector may take to stop the work
GONE = 10  # seconds without a connector (an update starts it anew) before it is no use to wait any longer
WORKS = "it works on a message from the web page now"


class Sessions:
    """rows: [{agent, name, native, title, at, cwd, works}], the newest first. Each agent answers by itself: one that fails is named in notes."""

    def __init__(self, brain: Path):
        self.found, self.notes, self.waits, self.lock, self.rows, self.count = {}, {}, set(), threading.Lock(), [], 0
        self.page = kept(brain)
        for agent in connector.DRIVERS:
            try:
                d = connector.driver(agent)
            except Exception:  # noqa: BLE001  its file is not there
                continue
            if agent != "claude" and agent not in connector.installed():
                continue  # its sessions are known to its program only
            self.waits.add(agent)
            threading.Thread(target=self.ask, args=(agent, d), daemon=True).start()

    def ask(self, agent: str, d) -> None:
        rows, note = [], ""
        try:
            rows = d.past("", ALL)
        except (Failed, OSError, subprocess.SubprocessError) as e:
            note = str(e).splitlines()[0][:200] if str(e) else "no answer"
        except Exception as e:  # noqa: BLE001  the lists of the others are there
            hookSafe.record(f"agent.{agent}.past", e)
            note = f"{type(e).__name__}: {e}"[:200]
        with self.lock:
            if agent not in self.waits:
                return  # it took too long
            self.waits.discard(agent)
            if note:
                self.notes[agent] = f"{d.NAME}: its sessions could not be read ({note})"
            self.found[agent] = [{**x, "agent": agent, "name": d.NAME} for x in rows]
            self.sort()

    def sort(self) -> None:
        rows = []
        for agent, found in self.found.items():
            mine = {k[1]: v for k, v in self.page.items() if k[0] == agent}
            for x in found:
                m = mine.pop(x["native"], None)
                rows.append({**x, "works": bool(m and m["works"]), **({"title": m["title"]} if m and m["title"] and m["named"] else {})})
            rows += [{"agent": agent, "name": connector.driver(agent).NAME, "native": n, **{k: m[k] for k in ("title", "at", "cwd", "works")}} for n, m in mine.items()]
        self.rows, self.count = sorted(rows, key=lambda x: -x["at"]), self.count + 1

    def wait(self, seconds: float = LIFE) -> None:
        end = time.monotonic() + seconds
        while self.waits and time.monotonic() < end:
            time.sleep(0.05)
        self.late()

    def late(self) -> None:
        with self.lock:
            for agent in self.waits:
                self.notes[agent] = f"{connector.driver(agent).NAME}: no answer"
            self.waits = set()
            self.count += 1


def kept(brain: Path) -> dict:
    """{(agent, native): session} of the web page's sessions on this computer."""
    out = {}
    for f in (journal.home(brain) / "sessions").glob("*.json"):
        m = journal.load(f, {})
        if isinstance(m, dict) and m.get("native") and m.get("agent") and m.get("cwd"):
            out[m["agent"], m["native"]] = {"title": m.get("title") or "", "named": m.get("named"), "at": m.get("at") or 0, "cwd": m["cwd"], "works": m.get("state") in ("running", "asks")}
    return out


def plain(text: str) -> str:
    """For the search: İ, I, ı and i are one letter."""
    return text.replace("İ", "i").replace("ı", "i").casefold()


def fits(rows: list[dict], words: str) -> list[dict]:
    all_ = plain(words).split()
    return [x for x in rows if all(w in plain(f"{x['title']} {x['name']} {x['cwd']}") for w in all_)] if all_ else rows


# ---- on the screen ----
def cut(text: str, width: int) -> str:
    """Exactly this wide, without control characters (a title is text of others)."""
    out, used = "", 0
    for c in " ".join(text.split()):
        if unicodedata.category(c)[0] == "C":
            continue
        w = 0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1
        if used + w > width - 1:
            out, used = out + "…", used + 1
            break
        out, used = out + c, used + w
    return out + " " * (width - used)


def shown(text: str) -> str:
    """Titles, folders and errors are texts of others: no control character of theirs reaches the terminal."""
    return "".join(c for c in text if unicodedata.category(c)[0] != "C")


def place(cwd: str) -> str:
    home = str(Path.home())
    return "~" + cwd[len(home):] if cwd == home or cwd.startswith(home + os.sep) else cwd


def line(x: dict, width: int) -> str:
    room = max(20, width - 34)
    where = min(38, room // 3)
    folder = place(x["cwd"])
    when = time.strftime("%Y-%m-%d %H:%M", time.localtime(x["at"])) if x["at"] else ""
    return f"{when:<16}  {cut(x['name'], 12)} {cut(x['title'], room - where - 1)} {cut(folder if len(folder) < where else '…' + folder[2 - where:], where)}"[:width]


def keys():
    """wait(seconds) -> a key ("" when none came): a letter, or up, down, pageUp, pageDown, home, end, enter, esc, back, quit."""
    if sys.platform == "win32":
        import msvcrt  # noqa: PLC0415
        special = {"H": "up", "P": "down", "I": "pageUp", "Q": "pageDown", "G": "home", "O": "end"}

        def wait(seconds: float) -> str:
            end = time.monotonic() + seconds
            while not msvcrt.kbhit():
                if time.monotonic() > end:
                    return ""
                time.sleep(0.02)
            c = msvcrt.getwch()
            if c in "\0\xe0":
                return special.get(msvcrt.getwch(), "")
            return {"\r": "enter", "\n": "enter", "\x1b": "esc", "\x08": "back", "\x7f": "back", "\x03": "quit"}.get(c, c if c.isprintable() else "")
        return wait, lambda: None
    import select  # noqa: PLC0415
    import termios  # noqa: PLC0415
    import tty  # noqa: PLC0415
    fd = sys.stdin.fileno()
    before = termios.tcgetattr(fd)
    tty.setcbreak(fd)
    waiting = bytearray()
    special = {b"[A": "up", b"[B": "down", b"OA": "up", b"OB": "down", b"[5~": "pageUp", b"[6~": "pageDown", b"[H": "home", b"[F": "end", b"[1~": "home", b"[4~": "end"}

    def wait(seconds: float) -> str:
        if not waiting:
            if not select.select([fd], [], [], seconds)[0]:
                return ""
            waiting.extend(os.read(fd, 1024) or b"\x03")
        if waiting[0] == 27:
            rest = bytes(waiting[1:])
            found = next((k for k in special if rest.startswith(k)), None)
            if found:
                del waiting[:1 + len(found)]
                return special[found]
            waiting.clear()
            return "esc" if not rest else ""
        size = 1 if waiting[0] < 0x80 else 2 if waiting[0] < 0xE0 else 3 if waiting[0] < 0xF0 else 4
        while len(waiting) < size and select.select([fd], [], [], 0.1)[0]:
            waiting.extend(os.read(fd, 1024))
        c = bytes(waiting[:size]).decode("utf-8", "replace")
        del waiting[:size]
        return {"\r": "enter", "\n": "enter", "\x08": "back", "\x7f": "back", "\x03": "quit", "\x04": "quit"}.get(c, c if c.isprintable() else "")
    return wait, lambda: termios.tcsetattr(fd, termios.TCSADRAIN, before)


def signs() -> None:
    """The console of Windows understands the signs that move the cursor from now on (Windows Terminal always does)."""
    if sys.platform == "win32":
        import ctypes  # noqa: PLC0415
        out, mode = ctypes.windll.kernel32.GetStdHandle(-11), ctypes.c_uint32()
        if ctypes.windll.kernel32.GetConsoleMode(out, ctypes.byref(mode)):
            ctypes.windll.kernel32.SetConsoleMode(out, mode.value | 4)


class Screen:
    """What is typed, what is chosen, what is shown."""

    def __init__(self, words: str = ""):
        self.words, self.at, self.top, self.moved, self.rows = words, 0, 0, False, []

    def take(self, rows: list[dict]) -> None:
        """New rows: the chosen one stays chosen once the user moved to it."""
        was = self.rows[self.at] if self.moved and self.at < len(self.rows) else None
        self.rows = fits(rows, self.words)
        key = was and (was["agent"], was["native"])
        self.at = next((n for n, x in enumerate(self.rows) if (x["agent"], x["native"]) == key), 0) if key else 0

    def key(self, k: str, page: int) -> str:
        """"" or what is to be done now: open, leave, search."""
        moves = {"up": -1, "down": 1, "pageUp": -page, "pageDown": page, "home": -ALL * 9, "end": ALL * 9}
        if k in moves:
            self.at, self.moved = max(0, min(len(self.rows) - 1, self.at + moves[k])), True
        elif k == "enter":
            return "open" if self.rows else ""
        elif k == "quit" or k == "esc" and not self.words:
            return "leave"
        elif k:
            self.words, self.moved = "" if k == "esc" else self.words[:-1] if k == "back" else self.words + k, False
            return "search"
        return ""

    def lines(self, width: int, height: int, notes: list[str], waits: int) -> list[str]:
        room = max(1, height - 3 - len(notes))
        self.top = max(0, min(self.at, max(self.top, self.at - room + 1), max(0, len(self.rows) - room)))
        out = [cut(f"Search: {self.words}_", width - 1), ""]
        out += [("\x1b[7m" if n == self.at else "") + line(x, width - 1) + ("\x1b[0m" if n == self.at else "") for n, x in enumerate(self.rows[self.top:self.top + room], self.top)]
        out += [] if self.rows else [cut("reading ..." if waits else "nothing found", width - 1)]
        out += [""] * (2 + room - len(out)) + [cut(n, width - 1) for n in notes]
        return [*out, cut(f"{len(self.rows)} sessions{', more are read' if waits else ''} · type to search · Enter opens · Esc leaves", width - 1)]


def choose(all_: Sessions, words: str) -> dict | None:
    wait, back = keys()
    signs()
    screen, count, size, end = Screen(words), -1, None, time.monotonic() + LIFE
    sys.stdout.write("\x1b[?1049h\x1b[?25l")
    try:
        while True:
            now = os.get_terminal_size()
            if all_.waits and time.monotonic() > end:
                all_.late()
            if count != all_.count or size != now:
                with all_.lock:
                    count, size = all_.count, now
                    screen.take(all_.rows)
                show(screen, now, all_)
            k = wait(0.2)
            if not k:
                continue
            do = screen.key(k, max(1, now.lines - 4))
            if do == "leave":
                return None
            if do == "open":
                return screen.rows[screen.at]
            if do == "search":
                screen.take(all_.rows)
            show(screen, now, all_)
    except KeyboardInterrupt:
        return None
    finally:
        back()
        sys.stdout.write("\x1b[?25h\x1b[?1049l")
        sys.stdout.flush()


def show(screen: Screen, size, all_: Sessions) -> None:
    sys.stdout.write("\x1b[H" + "\x1b[K\r\n".join(screen.lines(size.columns, size.lines, list(all_.notes.values()), len(all_.waits))) + "\x1b[J")
    sys.stdout.flush()


# ---- opening ----
def refuse(x: dict) -> str:
    """Why this one cannot be opened; "" when it can."""
    d = connector.driver(x["agent"])
    if not PLAIN.fullmatch(x["native"]) or x["native"][0] == "-":  # it becomes an argument of a command
        return "its id is not one brain can pass on"
    if not d.resume(x["native"])[0]:
        return f"{x['name']} is not installed here (or not on the PATH)"
    if not x["cwd"] or not os.path.isdir(x["cwd"]):
        return f"its folder is not there any more: {x['cwd'] or 'unknown'}"
    if x["works"]:
        return WORKS
    if d.openElsewhere(x["native"]):
        return "it is open in another terminal"
    return ""


def working(brain: Path, x: dict) -> str:
    """The page's id of this session while it works or has the next message in line; else ""."""
    for f in (journal.home(brain) / "sessions").glob("*.json"):
        m = journal.load(f, {})
        if m.get("native") == x["native"] and m.get("agent") == x["agent"]:
            return f.stem if m.get("state") in ("running", "asks") or any(not q.get("held") and not q.get("from") for q in m.get("queue") or []) else ""
    return ""


def freed(brain: Path, x: dict, ask=input) -> bool:
    """The user says whether its work is waited for or stopped; True when nobody works in it any more."""
    print(f"{WORKS[0].upper()}{WORKS[1:]}.\n  w  wait, and open it here when it is done\n  s  stop that work and open it here now", flush=True)
    try:
        while (say := ask("> ").strip().lower()) not in ("w", "s"):  # Ctrl+C leaves it
            pass
        ident, end, alone = working(brain, x), time.monotonic() + STOPS, None
        if say == "w":
            print("waiting", flush=True)
        elif ident:
            fsUtil.atomicWrite(folder(brain) / ident, b"")
        while working(brain, x):
            if say == "s" and time.monotonic() > end:
                (folder(brain) / ident).unlink(missing_ok=True)
                print("error: its work could not be stopped; is the connector running? brain agent status", file=sys.stderr)
                return False
            alone = alone or time.monotonic() if not service.running(brain) else None
            if say == "w" and alone and time.monotonic() - alone > GONE:
                print("error: the connector that watched over its work is not running, so nobody says when it is done: brain agent status", file=sys.stderr)
                return False
            time.sleep(0.3)
    except (KeyboardInterrupt, EOFError):
        return False
    return True


def folder(brain: Path) -> Path:
    f = journal.home(brain) / journal.ASIDE
    f.mkdir(parents=True, exist_ok=True)
    return f


def openIt(x: dict) -> int:
    command = connector.driver(x["agent"]).resume(x["native"])
    print(shown(f"{x['name']} · {x['title']} · {x['cwd']}"), flush=True)
    if sys.platform != "win32":
        os.chdir(x["cwd"])
        os.execv(command[0], command)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+C is for the agent
    return subprocess.call([*command], cwd=x["cwd"])


def run(brain: Path, words: list[str], json_: bool = False) -> int:
    """brain sessions [word ...] [--json]"""
    all_, words = Sessions(brain), " ".join(words)
    if json_ or not (sys.stdin.isatty() and sys.stdout.isatty()):
        all_.wait()
        rows = fits(all_.rows, words)
        if json_:
            import json  # noqa: PLC0415
            print(json.dumps([{k: x[k] for k in ("agent", "native", "title", "at", "cwd")} for x in rows], ensure_ascii=False))
        else:
            for x in rows:
                print(line(x, 140).rstrip())
        for note in all_.notes.values():
            print(shown(f"note: {note}"), file=sys.stderr)
        return 0
    x = choose(all_, words)
    if not x:
        return 0
    why = refuse(x)
    if why == WORKS:
        if not freed(brain, x):
            return 1
        why = refuse({**x, "works": False})
    if why:
        print(f"error: {why}", file=sys.stderr)
        return 1
    return openIt(x)
