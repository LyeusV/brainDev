"""brain sessions: one list for all agents."""

import io
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "runtime"))

from agent import agy, claude, codex, connector, journal, sessions  # noqa: E402
from core import paths  # noqa: E402


def one(native, title, at, cwd="/x"):
    return {"native": native, "title": title, "at": at, "cwd": cwd}


class TestSessions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.brain = Path(tmp.name) / "brain"
        self.brain.mkdir()
        for p in (mock.patch.object(paths, "DATA_DIR", Path(tmp.name) / "data"), mock.patch.object(connector, "find", lambda c: c),
                  mock.patch.object(claude, "past", return_value=[one("a", "Fix the lamp", 30), one("b", "Istanbul gezisi", 10)]),
                  mock.patch.object(codex, "past", return_value=[one("c", "Lamp in Codex", 20)]), mock.patch.object(agy, "past", return_value=[one("d", "x", 5)])):
            p.start()
            self.addCleanup(p.stop)

    def all(self):
        s = sessions.Sessions(self.brain)
        s.wait(20)
        return s

    def testAllAgentsInOneList(self):
        s = self.all()
        self.assertEqual([(x["native"], x["name"]) for x in s.rows], [("a", "Claude"), ("c", "Codex"), ("b", "Claude"), ("d", "Antigravity")])
        self.assertEqual([x["native"] for x in sessions.fits(s.rows, "lamp cod")], ["c"])
        self.assertEqual([x["native"] for x in sessions.fits(s.rows, "İSTANBUL")], ["b"])

    def testOneThatFailsHidesNoOther(self):
        with mock.patch.object(codex, "past", side_effect=OSError("no\nway")), mock.patch.object(agy, "past", side_effect=lambda *_: time.sleep(9)):
            s = sessions.Sessions(self.brain)
            s.wait(1)
        self.assertEqual([x["native"] for x in s.rows], ["a", "b"])
        self.assertEqual(s.notes, {"codex": "Codex: its sessions could not be read (no)", "agy": "Antigravity: no answer"})

    def testNotInstalled(self):
        with mock.patch.object(connector, "find", lambda c: ""):
            self.assertEqual([x["native"] for x in self.all().rows], ["a", "b"])

    def testNamesOfThePage(self):
        """A name given on the page counts here too; a session that its agent does not list is there as well."""
        b = journal.Journal(self.brain)
        b.make("1" * 8 + "-1111-4111-8111-" + "1" * 12, agent="claude", cwd="/x", title="My lamp", native="a", named="hand", state="running")
        b.make("2" * 8 + "-1111-4111-8111-" + "1" * 12, agent="codex", cwd="/y", title="From the page", native="p")
        b.make("3" * 8 + "-1111-4111-8111-" + "1" * 12, agent="claude", cwd="/x", title="first words", native="b")
        rows = {x["native"]: x for x in self.all().rows}
        self.assertEqual((rows["a"]["title"], rows["a"]["works"], rows["p"]["title"], rows["b"]["title"]), ("My lamp", True, "From the page", "Istanbul gezisi"))

    def testPrinted(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), mock.patch.object(agy, "past", side_effect=OSError("x")):
            self.assertEqual(sessions.run(self.brain, ["lamp"]), 0)
            self.assertEqual(sessions.run(self.brain, [], True), 0)
        self.assertEqual(out.getvalue().count("\n"), 3)
        self.assertIn('"native": "a"', out.getvalue())
        self.assertIn("note: Antigravity", err.getvalue())

    def testWhyNotOpened(self):
        row = {"agent": "codex", "name": "Codex", "works": False, **one("c", "t", 1, str(self.brain))}
        with mock.patch.object(codex, "find", return_value="codex"):
            self.assertEqual(sessions.refuse(row), "")
            self.assertIn("folder", sessions.refuse({**row, "cwd": str(self.brain / "gone")}))
            self.assertEqual(sessions.shown("a\x1b]52;c;x\x07b\u202e ğ"), "a]52;c;xb ğ")
            for odd in ("-x", "a&calc", "a b"):
                self.assertIn("id", sessions.refuse({**row, "native": odd}))
            self.assertIn("web page", sessions.refuse({**row, "works": True}))
        with mock.patch.object(codex, "find", return_value=""):
            self.assertIn("not installed", sessions.refuse(row))
        with mock.patch.object(claude, "find", return_value="claude"), mock.patch.object(claude, "openElsewhere", return_value=True):
            self.assertIn("another terminal", sessions.refuse({**row, "agent": "claude"}))
        self.assertEqual([d.resume("x")[1:] for d in (claude, codex, agy)], [["--resume", "x"], ["resume", "x"], ["--conversation", "x"]])

    def testOneThatWorks(self):
        """It is waited for or stopped, as the user says; the one of another session goes on."""
        b, ident = journal.Journal(self.brain), "1" * 8 + "-1111-4111-8111-" + "1" * 12
        b.make(ident, agent="claude", cwd="/x", title="t", native="a", state="running")
        x, asked = {"agent": "claude", "native": "a"}, journal.home(self.brain) / journal.ASIDE / ident
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            self.assertFalse(sessions.freed(self.brain, x, mock.Mock(side_effect=["", "x", KeyboardInterrupt])))  # only w and s count, Ctrl+C leaves it
            self.assertFalse(asked.exists())
            with mock.patch.object(sessions, "STOPS", 0):  # nobody there who stops it: the wish does not stay for later
                self.assertFalse(sessions.freed(self.brain, x, lambda _: "s"))
            self.assertFalse(asked.exists())
            self.assertIn("could not be stopped", err.getvalue())
            with mock.patch.object(sessions, "GONE", 0.1):  # waited for, but nobody is there who would say that it is done
                self.assertFalse(sessions.freed(self.brain, x, lambda _: "w"))
                self.assertIn("connector", err.getvalue())
            for say in "sw":
                b.set(ident, state="running")
                got = []
                t = threading.Thread(target=lambda say=say, got=got: got.append(sessions.freed(self.brain, x, lambda _: say)), daemon=True)
                t.start()
                time.sleep(0.6)
                self.assertEqual((got, asked.exists()), ([], say == "s"))
                asked.unlink(missing_ok=True)
                b.set(ident, state="idle")
                t.join(10)
                self.assertEqual(got, [True])

    def testScreen(self):
        rows = [{"agent": "claude", "name": "Claude", **one(str(n), f"title {n}", n)} for n in range(50)]
        s = sessions.Screen()
        s.take(rows)
        for k in ("down", "down", "up", "pageDown"):
            self.assertEqual(s.key(k, 10), "")
        self.assertEqual(s.at, 11)
        s.take([{"agent": "codex", "name": "Codex", **one("new", "new", 99)}, *rows])
        self.assertEqual(s.rows[s.at]["native"], "11")
        shown = s.lines(80, 12, ["a note"], 1)
        self.assertEqual((len(shown), max(len(x) for x in shown if "\x1b" not in x)), (12, 79))
        self.assertEqual(sum("\x1b[7m" in x and "title 11 " in x for x in shown), 1)
        self.assertEqual((s.key("4", 10), s.key("2", 10)), ("search", "search"))
        s.take(rows)
        self.assertEqual(([x["native"] for x in s.rows], s.at, s.key("enter", 10)), (["42"], 0, "open"))
        self.assertEqual((s.key("esc", 10), s.words, s.key("esc", 10)), ("search", "", "leave"))
        s.take([])
        self.assertEqual((s.key("enter", 10), s.key("down", 10), s.at), ("", "", 0))
        self.assertTrue(all(len(x) < 30 for x in s.lines(30, 5, [], 0)))

    def testTheFolderIsShort(self):
        home = str(Path.home())
        self.assertEqual([sessions.place(x) for x in (home, home + os.sep + "a", home + "er", "/x")], ["~", "~" + os.sep + "a", home + "er", "/x"])

    def testTitlesAreOnlyText(self):
        self.assertEqual(sessions.cut("a\x1b[31mb\tc\u202e", 12), "a[31mb c    ")
        self.assertEqual(sessions.cut("日本語", 5), "日本…")
        self.assertEqual(sessions.cut("abcdef", 4), "abc…")

    @unittest.skipIf(sys.platform == "win32", "the keys of a POSIX terminal")
    def testKeysOfATerminal(self):
        import pty  # noqa: PLC0415
        pid, fd = pty.fork()
        if pid == 0:
            wait, back = sessions.keys()
            sys.stdout.write("go\n")
            sys.stdout.flush()
            got = []
            while not got or got[-1] != "quit":
                if k := wait(5):
                    got.append(k)
            back()
            sys.stdout.write("|".join(got) + "\n")
            sys.stdout.flush()
            os._exit(0)
        said = b""
        while b"go" not in said:
            said += os.read(fd, 100)
        for k in (b"\x1b[B", b"\x1b[5~", "ş".encode(), b"\x7f", b"\x1b", b"\r", b"ab", b"\x04"):
            os.write(fd, k)
            time.sleep(0.1)
        while b"quit" not in said:
            said += os.read(fd, 1000)
        os.waitpid(pid, 0)
        self.assertIn("down|pageUp|ş|back|esc|enter|a|b|quit", said.decode())


if __name__ == "__main__":
    unittest.main()
