"""Random days of two phones on the web page (web/test/phone.mts: the page's own code), the PC and an agent that write at the same
time, and git sync between PC and server. Connections drop, answers get lost, the tunnel answers in the server's place, the
server starts again, the page is loaded again in the middle of sending. At the end, with the connection back: nothing waits
any more but what was refused, every word is still somewhere (in its note, in trash/, or on the phone, marked), nothing was
added twice, and the phones' own copies are what the server has."""

import contextlib
import io
import json
import random
import shutil
import subprocess
import threading
from datetime import date
from pathlib import Path
from unittest import mock

from tests.fuzz.common import Folder, files, two, write

from core import fsUtil, lock, names
from sync import sync
from web import once
from web.app import Web
from web.panels.base import PanelError
from web.panels import plans as plansPanel
from web.serve import Handler, makeServer, bindSocket
from web.store import Store

NODE, PHONE = shutil.which("node"), Path(__file__).resolve().parents[2] / "web" / "test" / "phone.mts"
STEPS = 70
WEIGHTS = {"connect": 14, "reload": 3, "planAdd": 9, "planTick": 8, "planEdit": 9, "planDelete": 4, "planMove": 1, "promote": 3, "taskAdd": 4, "taskEdit": 8,
           "taskMove": 6, "taskTrash": 2, "noteNew": 6, "noteEdit": 14, "noteTrash": 4, "restore": 3, "capture": 4, "picture": 2, "takeBack": 2}
NEW = {"planAdd", "taskAdd", "noteNew", "capture", "picture"}  # their word may be there once only


class Access:
    host = ""

    def identity(self, headers, cookies):
        return "me@example.com" if "CF_Authorization=good" in (headers.get("Cookie") or "") else None


class Days:
    def __init__(self, root: Path, seed: int):
        self.r, self.seed, self.n, self.log, self.words, self.once = random.Random(seed), seed, 0, [], {}, set()
        self.net = {"a": "ok", "b": "ok"}
        today = names.dayRel("plans", f"{date.today():%Y-%m-%d}")
        notes = {today: "# x\n\n## Plan\n- [ ] milk\n- [ ] report\n  two pages\n- [x] walk\n", "projects/app/app.md": "# app\n",
                 "tasks/task-2026-01-01.md": "---\ntype: task\nstatus: active\n---\n# Old job\n\n## Notes\nfirst\n",
                 **{f"notes/n{i}.md": f"note {i}\n" for i in range(5)}, "private/p.md": "secret\n", "knowledge/k.md": "known\n"}
        self.pc, self.server = two(root, notes)
        self.start()
        self.phones = {p: subprocess.Popen([NODE, "--disable-warning=ExperimentalWarning", str(PHONE), self.base, p], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=subprocess.PIPE, encoding="utf-8") for p in self.net}
        for p in self.net:
            self.ask(p, "connect")  # a page that never saw its brain shows nothing

    def start(self) -> None:
        days, sock = self, bindSocket("127.0.0.1", 0)
        port = sock.getsockname()[1]
        self.base, access = f"http://127.0.0.1:{port}", Access()
        access.host = f"127.0.0.1:{port}"
        self.makeWeb = lambda: Web(Store(self.server), "0", access=access, port=port)

        class Faulty(Handler):
            def answer(self, method):
                how = days.net.get(self.headers.get("X-Phone"), "ok")
                if how == "flaky":
                    how = days.r.choice(["ok", "ok", "ok", "lost", "down", "page"])
                if how == "down":
                    self.close_connection = True
                    self.connection.close()
                    return
                if how == "page":  # the tunnel's own page: the server is not there
                    self.drop(int(self.headers.get("content-length") or 0))
                    self.send_response_only(502)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if how == "lost":
                    out, self.wfile = self.wfile, io.BytesIO()
                    super().answer(method)
                    self.wfile = out
                    self.close_connection = True
                    self.connection.close()
                    return
                super().answer(method)
        self.http = makeServer(self.makeWeb(), sock)
        self.http.RequestHandlerClass = type("Bound", (Faulty,), {"web": self.http.RequestHandlerClass.web})
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def restart(self) -> None:
        once.KNOWN.clear()
        self.http.RequestHandlerClass.web = self.makeWeb()

    def word(self) -> str:
        self.n += 1
        return f"T{self.seed}x{self.n}y"

    # the phones
    def tell(self, phone: str, what: str) -> str:
        w, p = self.word(), self.phones[phone]
        self.asked = f"{phone} {what} {w}"
        p.stdin.write(json.dumps({"do": what, "n": self.r.random(), "m": self.r.random(), "word": w}) + "\n")
        p.stdin.flush()
        return w

    def hear(self, phone: str, what: str, w: str):
        line = self.phones[phone].stdout.readline()
        if not line:
            raise AssertionError(f"phone {phone} died: {self.phones[phone].stderr.read()[-1500:]}")
        got = json.loads(line)
        said = got["said"]
        if isinstance(said, dict) and "failed" in said and said["failed"] not in ("network", "notFound", "notKept", "changedMeanwhile"):
            raise AssertionError(f"{phone} {what}: {said['failed']}")
        if what in ("planAdd", "planEdit", "taskAdd", "taskEdit", "noteNew", "noteEdit", "capture", "picture") and said in ("waits", "sent", "kept", "changedMeanwhile", "network"):
            self.words[w] = f"{phone} {what}"
            if what in NEW:
                self.once.add(w)
        for text in got["dropped"]:  # the user took it back before it was sent
            for known in [k for k in self.words if k in text]:
                del self.words[known]
        self.log.append(f"{phone} [{self.net[phone]}] {what} {w}: {json.dumps(said)[:160] if what not in ('state', 'shown') else ''}")
        return said

    def ask(self, phone: str, what: str):
        return self.hear(phone, what, self.tell(phone, what))

    def step(self) -> None:
        x = self.r.random()
        if x < 0.14:
            phone = self.r.choice("ab")
            self.net[phone] = self.r.choice(["ok", "ok", "down", "down", "lost", "flaky", "page"])
            if self.net[phone] != "ok" and self.r.random() < 0.8:
                self.ask(phone, "connect")
        elif x < 0.17:
            self.restart()
            self.log.append("server restarted")
        elif x < 0.27:
            self.turn()
        elif x < 0.40:
            self.desk()
        elif x < 0.50:  # both at once
            asked = [(p, what, self.tell(p, what)) for p in "ab" for what in self.r.choices(list(WEIGHTS), list(WEIGHTS.values()))]
            for one in asked:
                self.hear(*one)
        else:
            self.ask(self.r.choice("ab"), self.r.choices(list(WEIGHTS), list(WEIGHTS.values()))[0])

    # the other writers
    def turn(self) -> None:
        for m in self.r.sample([self.pc, self.server], 2):
            with contextlib.redirect_stdout(io.StringIO()):
                self.log.append(f"{m.name} sync {sync.tick(m)}")

    def desk(self) -> None:
        """An agent, on the PC or the server: writes under a note or a task, adds and ticks plan items, moves a note to the trash."""
        m, w = self.r.choice([self.pc, self.server]), self.word()
        x, store = self.r.random(), Store(m)
        if x < 0.5:
            rel = self.r.choice(sorted(p.relative_to(m).as_posix() for top in ("notes", "tasks", "private", "knowledge", "projects") for p in (m / top).rglob("*.md")))
            with lock.held(m, "notes"), lock.held(m, "tasks"):
                write(m, rel, fsUtil.readNote(m / rel).rstrip("\n") + f"\n{w}\n")
            what = "wrote " + rel
        else:
            with contextlib.suppress(PanelError):
                if x < 0.8:
                    plansPanel.add(store, {"text": w})
                    self.once.add(w)
                else:
                    days = [(d, i) for d in plansPanel.data(store, {})["days"] for i in d["items"]]
                    if not days:
                        return
                    d, i = self.r.choice(days)
                    self.once = {known for known in self.once if known not in i["text"]}  # changed on one machine, moved on the other: sync keeps both lines
                    plansPanel.editItem(store, {"day": d["day"], "line": i["line"], "text": i["text"], "newText": f"{i['text']} {w}"})
            what = "plan"
        if any(w in t.decode("utf-8", "replace") for t in files(m).values()):
            self.words[w] = f"{m.name} {what}"
        self.log.append(f"{m.name} {what} {w}")

    def end(self) -> str | None:
        self.net = dict.fromkeys(self.net, "ok")
        for _ in range(3):
            for p in self.phones:
                self.ask(p, "connect")
            self.turn()
            self.turn()
        for p in self.phones:
            self.ask(p, "connect")
        here, there = files(self.server), files(self.pc)
        text = b"\n".join(here.values()).decode("utf-8", "replace")
        states = {p: self.ask(p, "state") for p in self.phones}
        for p, s in states.items():
            if waits := [x for x in s["line"] if not x.get("refused") and not under(x, s["line"])]:
                return f"phone {p} still waits with {waits}"
        marked = json.dumps(states, ensure_ascii=False)
        for w, where in self.words.items():
            if w not in text and w not in marked:
                return f"lost: {w} ({where})"
        live = {rel: t.decode("utf-8", "replace") for rel, t in here.items() if not rel.startswith("trash/") and ".conflict-" not in rel}
        for w in self.once:
            found = [(rel, line) for rel, t in live.items() for line in t.splitlines() if w in line]
            if len({line.lstrip("# ") for _, line in found}) > 1 or len({rel for rel, _ in found}) > 1 or sum(not line.startswith("#") for _, line in found) > 1:
                return f"twice: {w} {found}"
        for w in self.once:  # a capture came with all its files, each once
            for rel, t in live.items():
                if w in t and "film.mp4" in t.lower():
                    for what in ("film", "list"):
                        n = sum(x.startswith(f"{what} of #{w[1:]}#") for x in live.values())
                        if n != 1:
                            return f"{rel} has its {what} {n} times"
        diff = {rel for rel in here.keys() | there.keys() if here.get(rel) != there.get(rel)}
        if diff:
            return f"PC and server differ: {sorted(diff)[:5]}"
        for p in self.phones:
            s = self.ask(p, "shown")
            if not s["kept"]:
                return f"phone {p} keeps nothing"
            line = states[p]["line"]
            for panel, rows in (("plans", lambda d: [(x["day"], i["text"], i["done"], i["notes"]) for x in d["days"] for i in x["items"]]),
                                ("tasks", lambda d: sorted((x["path"], x["hash"], x["status"]) for x in d["tasks"])),
                                ("notes", lambda d: sorted((n["path"], n["preview"], n["name"], n["folder"], n["private"]) for n in d["notes"]))):
                if not line and rows(s[panel]) != rows(s["kept"][panel]):
                    return f"phone {p} keeps other {panel}: {rows(s['kept'][panel])} not {rows(s[panel])}"
            for rel, kept in s["kept"]["texts"].items():
                if kept != fsUtil.readNote(self.server / rel):
                    return f"phone {p} keeps another {rel}"
        return None

    def close(self) -> None:
        for p in self.phones.values():
            p.kill()
            p.communicate()
        self.http.shutdown()
        self.http.server_close()


def under(x: dict, line: list) -> bool:
    """It stands on one that was refused."""
    body = x.get("body") or {}
    for y in line[:line.index(x)]:
        other = y.get("body") or {}
        if (y["id"] in (body.get("of"), body.get("itemId")) or y["id"] in (body.get("path") or "") or body.get("path") and other.get("path") == body["path"]) \
                and (y.get("refused") or under(y, line)):
            return True
    return False


def run(seed: int) -> str | None:
    if not NODE:
        return "node is missing"
    with Folder() as root:
        days = Days(root, seed)
        try:
            with mock.patch.object(once, "WRITING", once.WRITING):
                for _ in range(STEPS):
                    days.step()
                wrong = days.end()
        except AssertionError as e:
            wrong = str(e)
        finally:
            days.close()
        return wrong and wrong + "\n" + "\n".join(days.log)
