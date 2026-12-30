import re
import io
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from contextlib import redirect_stdout
from unittest import mock
from tests import ready
from tests.helpers import run

from context import build as context  # noqa: E402
from core import names, sections  # noqa: E402
from memory import cardReminder, cards  # noqa: E402


class TestCardHeading(unittest.TestCase):
    def testNewAndOldHeadings(self):
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · user block · ab12cd34"),
                         {"date": "2026-12-13", "time": "14:05", "topic": "user block", "session": "ab12cd34", "keep": False})
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · deploy fix"),
                         {"date": "2026-12-13", "time": "14:05", "topic": "deploy fix", "session": None, "keep": False})
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · a · b · --------")["session"], "--------")
        old = cards.parse("## 2026-12-10 14:00 · website · redesign")  # review 3 nit 14: no hex: part of the topic
        self.assertEqual((old["topic"], old["session"]), ("website · redesign", None))
        self.assertFalse(cards.parse("## 2026-12-10 14:00 · fix [keep] notes")["keep"])  # [keep] only at the end
        self.assertTrue(cards.parse("## 2026-12-10 14:00 · fix · ab12cd34 [keep]")["keep"])
        self.assertEqual(cards.parse("## 2026-12-13 14:05 · a · b · --------")["topic"], "a · b")
        self.assertIsNone(cards.parse("## Notes"))
        self.assertIsNone(cards.parse("# Last Sessions"))

    def testNewCardArchivedWithSession(self):
        with tempfile.TemporaryDirectory() as t:
            brain = Path(t)
            (brain / "lastSessions").mkdir()
            for d in range(9, 3, -1):
                (brain / "lastSessions" / f"session-2026-12-{d:02d}-1000-claude-abcd{d:04d}.md").write_text(
                    f"## 2026-12-{d:02d} 10:00 · task {d} · abcd{d:04d}\n- x{d}\n**Decision:** d{d}\n", encoding="utf-8")
            self.assertEqual(cards.archive(brain, datetime(2026, 12, 10)), 5)
            day = (brain / "diary" / "diary-2026-12-04-1000-claude-abcd0004.md").read_text(encoding="utf-8")
            self.assertIn("## 2026-12-04 10:00 · task 4 · abcd0004\n- x4\n**Decision:** d4", day)


NOW = datetime(2026, 12, 13, 9, 0)


def card(day, topic, body="- x", session=None, time="10:00", keep=False):
    return (f"## {day} {time} · {topic}" + (f" · {session}" if session else "") + (" [keep]" if keep else "")
            + f"\n{body}\n\n")


class TestArchive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        (self.brain / "memory").mkdir()
        (self.brain / "lastSessions").mkdir()
        (self.brain / "projects" / "notesApp").mkdir(parents=True)
        (self.brain / "projects" / "notesApp" / "notesApp.md").write_text(
            "# notesApp\n\n## Next\n- [ ] a\n\n## Decisions\n- 2026-12-01: old one. Why: x.\n", encoding="utf-8")
        (self.brain / "memory" / "threads.md").write_text(
            "# Open Threads\n\n### sync\nStatus: open (2026-12-01)\nNext step: y\n\n## Closed\n\n### done\nz\n",
            encoding="utf-8")
        self.folder = self.brain / "lastSessions"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, *cards_):
        """One file per card (a session each); the name has no session, so the heading alone gives it."""
        for f in self.folder.glob("*.md"):
            f.unlink()
        for n, c in enumerate(cards_):
            m = re.match(r"## (\S+) (\d\d):(\d\d)", c)
            name = f"{m.group(1)}-{m.group(2)}{m.group(3)}" if m else "2026-12-13-0000"
            (self.folder / f"session-{name}-unknown-unknown-{n + 2}.md").write_text(c, encoding="utf-8")

    def live(self):
        return cards.liveText(self.brain)[1]

    def size(self):
        return sum(len(f.read_text(encoding="utf-8")) for f in self.folder.glob("*.md"))

    def read(self, rel):
        return (self.brain / rel).read_text(encoding="utf-8")

    def diary(self, day):
        """The cards of this day that were moved, one after the other by name."""
        return "".join(f.read_text(encoding="utf-8") for f in sorted((self.brain / "diary").glob(f"diary-{day}-*.md")))

    def snapshot(self):
        return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.brain.rglob("*") if p.is_file()}

    def testByDateNotOrder(self):  # s06: a parallel session put its newer card below an older one
        self.write(card("2026-12-05", "old top"), card("2026-12-13", "today", session="aaaaaaaa"),
                   card("2026-12-11", "last day a"), card("2026-12-11", "last day b", time="12:00"),
                   card("2026-12-10", "older"))
        self.assertEqual(cards.archive(self.brain, NOW), 2)
        text = self.live()
        self.assertTrue(text.startswith("## 2026-12-13 10:00 · today · aaaaaaaa"))
        self.assertLess(text.index("last day b"), text.index("last day a"))  # newest first
        self.assertNotIn("old top", text)
        self.assertNotIn("older", text)
        self.assertIn("## 2026-12-05 10:00 · old top\n- x\n", self.diary("2026-12-05"))
        self.assertIn("## 2026-12-10 10:00 · older\n- x\n", self.diary("2026-12-10"))
        self.assertEqual(cards.archive(self.brain, NOW), 0)

    def testAfterBreakLastDayStays(self):
        self.write(card("2026-11-20", "before break"), card("2026-11-02", "long ago"))
        self.assertEqual(cards.archive(self.brain, NOW), 1)
        self.assertIn("before break", self.live())

    def testCap(self):
        big = "- " + "y" * 600
        self.write(*[card("2026-12-13", f"t{h}", big, time=f"{h:02d}:00") for h in range(10, 17)])
        moved = cards.archive(self.brain, NOW)
        text = self.live()
        self.assertLessEqual(self.size(), cards.CAP)
        self.assertGreater(moved, 0)
        self.assertIn("16:00 · t16", text)
        self.assertNotIn("10:00 · t10", text)  # oldest first, even today
        self.assertIn("10:00 · t10", self.diary("2026-12-13"))

    def testNewestNeverMovesEvenOverCap(self):
        self.write(card("2026-12-13", "huge", "- " + "z" * 4000))
        self.assertEqual(cards.archive(self.brain, NOW), 0)

    def testKeep(self):
        self.write(card("2026-12-13", "now"), card("2026-12-12", "y"), card("2026-12-01", "pinned", keep=True), card("2026-12-02", "plain"))
        self.assertEqual(cards.parse("## 2026-12-01 10:00 · pinned [keep]")["keep"], True)
        self.assertEqual(cards.parse("## 2026-12-01 10:00 · pinned · ab12cd34 [KEEP]")["session"], "ab12cd34")
        self.assertEqual(cards.archive(self.brain, NOW), 1)
        self.assertIn("pinned [keep]", self.live())
        # over the cap a [keep] card moves too, but after every other card
        big = "- " + "y" * 1200
        self.write(card("2026-12-13", "new", big, time="12:00"), card("2026-12-13", "mid", big, time="11:00"),
                   card("2026-12-12", "pinned2", big, keep=True))
        cards.archive(self.brain, NOW)
        text = self.live()
        self.assertIn("new", text)
        self.assertIn("pinned2", text)
        self.assertNotIn("mid", text)
        self.write(card("2026-12-13", "new", big, time="12:00"), card("2026-12-12", "pinned3", big + big, keep=True))
        cards.archive(self.brain, NOW)
        self.assertNotIn("pinned3", self.live())
        self.assertIn("10:00 · pinned3 [keep]\n", self.diary("2026-12-12"))

    def testOldAndNewHeadings(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "new style", session="ab12cd34"),
                   card("2026-12-01", "old style", "- done: a\n- next: b", time="09:00"))
        cards.archive(self.brain, NOW)
        self.assertEqual(self.names(), ["diary-2026-12-01-0900-unknown-unknown-5.md", "diary-2026-12-01-1000-unknown-unknown-4.md"])
        self.assertEqual(self.read("diary/diary-2026-12-01-0900-unknown-unknown-5.md"), "## 2026-12-01 09:00 · old style\n- done: a\n- next: b\n\n")

    def names(self):
        return sorted(f.name for f in (self.brain / "diary").glob("*.md"))

    def testTheCardIsMovedAsItsOwnFile(self):
        """The same name with diary in place of session, the same bytes; the day's own note is not touched, nor made."""
        (self.brain / "diary").mkdir()
        mine = "# 2026-12-02\n\n## Notes\nmine\n\n## Sessions\n### 09:00 · one of 0.49\n- x\n"
        (self.brain / "diary" / "diary-2026-12-02.md").write_text(mine, encoding="utf-8")
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"))
        text = "---\ntags: [a]\n---\n" + card("2026-12-02", "b", "- [[shop]]\n**Open:** more", session="3fc8010a")
        (self.folder / "session-2026-12-02-1000-antigravity-3fc8010a.md").write_text(text, encoding="utf-8")
        (self.folder / "my own name.md").write_text(card("2026-12-01", "a", session="abcd1234"), encoding="utf-8")
        self.assertEqual(cards.archive(self.brain, NOW), 2)
        self.assertEqual(self.names(), ["diary-2026-12-01-1000-unknown-abcd1234.md", "diary-2026-12-02-1000-antigravity-3fc8010a.md", "diary-2026-12-02.md"])
        self.assertEqual(self.read("diary/diary-2026-12-02-1000-antigravity-3fc8010a.md"), text)
        self.assertEqual((self.brain / "diary/diary-2026-12-02.md").read_text(encoding="utf-8"), mine)
        self.assertIn("### b\nStatus: open (2026-12-02)", self.read("memory/threads.md"))
        self.assertEqual([names.dayOf(n, "diary") for n in self.names()], [None, None, "2026-12-02"])
        self.assertTrue(cards.isMoved("diary/diary-2026-12-02-1000-antigravity-3fc8010a.md"))
        self.assertFalse(cards.isMoved("diary/diary-2026-12-02.md") or cards.isMoved("notes/diary-2026-12-02-1000-claude-3fc8010a.md"))

    def testAPlaceThatIsTaken(self):
        """The other computer's move, an older text of the card, another text: nothing twice, nothing written over."""
        (self.brain / "diary").mkdir()
        place = self.brain / "diary/diary-2026-12-01-1000-claude-abcd0001.md"
        whole = card("2026-12-01", "t", "- one\n- two", session="abcd0001")
        for there, after in ((whole, [whole]), (card("2026-12-01", "t", "- one", session="abcd0001"), [whole]), (whole + "\nmy own line\n", [whole, whole + "\nmy own line\n"])):
            with self.subTest(there=there):
                for f in (self.brain / "diary").glob("*.md"):
                    f.unlink()
                place.write_text(there, encoding="utf-8")
                self.write(card("2026-12-13", "x"), card("2026-12-12", "y"))
                (self.folder / "session-2026-12-01-1000-claude-abcd0001.md").write_text(whole, encoding="utf-8")
                self.assertEqual(cards.archive(self.brain, NOW), 1)
                self.assertEqual([f.read_text(encoding="utf-8") for f in sorted((self.brain / "diary").glob("*.md"))], after)
                self.assertEqual(cards.archive(self.brain, NOW), 0)

    def testOpenToThreads(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"),
                   card("2026-12-03", "deploy fix", "- a\n**Open:** test on laptop\n**Open:** ask about sync"),
                   card("2026-12-02", "sync", "**Open:** again"), card("2026-12-01", "quiet", "**Open:** none"))
        cards.archive(self.brain, NOW)
        threads = self.read("memory/threads.md")
        self.assertIn("### deploy fix\nStatus: open (2026-12-03)\nNext step: test on laptop; ask about sync\n\n## Closed",
                      threads)
        self.assertEqual(threads.count("### sync"), 1)  # topic already there
        self.assertNotIn("quiet", threads)
        self.assertTrue(threads.startswith("# Open Threads\n\n### sync"))

    def testThreadsCreatedIfMissing(self):
        (self.brain / "memory" / "threads.md").unlink()
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t", "**Open:** o"))
        cards.archive(self.brain, NOW)
        self.assertEqual(self.read("memory/threads.md"),
                         "# Open Threads\n\n### t\nStatus: open (2026-12-01)\nNext step: o\n\n## Closed\n")

    def testDecisionToProject(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"),
                   card("2026-12-04", "storage", "**Project:** [[notesApp]]\n**Decision:** use SQLite. Why: speed."),
                   card("2026-12-03", "x", "**Project:** [[projects/notesApp/notesApp]]\n**Decision:** LF only"),
                   card("2026-12-02", "misc", "**Decision:** something"),
                   card("2026-12-01", "z", "**Project:** ghost\n**Decision:** lost?"),
                   card("2026-11-30", "notesApp", "**Decision:** old one"))
        out = cards.plan(self.brain, NOW)["lines"]
        self.assertTrue(any("no project note for 'ghost'" in l for l in out))
        self.assertTrue(any("card names no project" in l for l in out))
        cards.archive(self.brain, NOW)
        note = self.read("projects/notesApp/notesApp.md")
        self.assertTrue(note.endswith("## Decisions\n- 2026-12-01: old one. Why: x.\n- 2026-12-03: LF only\n"
                                      "- 2026-12-04: use SQLite. Why: speed.\n"))
        self.assertFalse((self.brain / "projects" / "ghost").exists())
        self.assertIn("**Decision:** something", self.diary("2026-12-02"))  # never lost

    def testFiledOnceWhateverTheTextLooksLike(self):
        related = "\n".join(sections.BLOCKS["related"])
        for n, body in enumerate(("```brain doctor``` says fine\n## 2026-12-10 11:00 · more · 11111111\n- y",
                                  "```\nnever closed\n## a line\n- y", f"quoted:\n{related}\n- y", "~~~\n```\n~~~\n```x\n- y")):
            with self.subTest(body=body):
                self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-10", f"odd{n}", body), card("2026-12-09", f"plain{n}"))
                self.assertEqual(cards.archive(self.brain, NOW), 2)
                self.assertEqual(cards.archive(self.brain, NOW), 0)
                self.assertEqual(self.diary("2026-12-10").count(f"· odd{n}"), 1)
                for f in (self.brain / "diary").glob("*.md"):
                    f.unlink()

    def testHeldCardDoesNotStopTheOthers(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "held"), card("2026-12-02", "free"))
        real = cards.fsUtil.unlink

        def unlink(path):
            if "2026-12-01" in path.name:
                raise PermissionError(13, "in use")
            real(path)
        with mock.patch.object(cards.fsUtil, "unlink", unlink):
            self.assertEqual([cards.archive(self.brain, NOW) for _ in range(2)], [1, 0])
        self.assertEqual(cards.archive(self.brain, NOW), 1)
        self.assertEqual(self.diary("2026-12-01").count("· held"), 1)

    def testReadOnlyCardIsFiled(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "old"))
        for f in (self.brain / "lastSessions").glob("*2026-12-01*"):
            f.chmod(0o444)
        self.assertEqual(cards.archive(self.brain, NOW), 1)

    def testOpenWorkUnderAClosedTopic(self):
        threads = self.brain / "memory" / "threads.md"
        for status, n in (("Status: done (2026-11-30)\nNext step: before 2027-01-01", 2), ("Status: done (2026-12-01)", 1), ("Status: done", 2)):
            threads.write_text(f"# Open Threads\n\n## Closed\n\n### Shop\n{status}\n", encoding="utf-8")
            self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "shop", "**Open:** pay the rent"))
            cards.archive(self.brain, NOW)
            text = threads.read_text(encoding="utf-8")
            self.assertEqual(text.lower().count("### shop"), n, text)
            self.assertEqual("### shop\nStatus: open (2026-12-01)\nNext step: pay the rent\n" in text.split("## Closed")[0], n == 2)
            for f in (self.brain / "diary").glob("*.md"):
                f.unlink()

    def testWhatTheMarksSay(self):
        self.assertEqual(cards.said("**Decision:**\n**Open:**\n**Project:** [[shop]]", "Decision"), [])
        self.assertEqual(cards.said("**Open:**\n- one\n  - two\n\n- three\n**Open:** four\n- five", "Open"), ["one", "two", "four"])
        self.assertEqual(cards.said("- **Open:**\n  - under\n- not it\n- **Open:** none.", "Open"), ["under"])
        self.assertIsNone(cards.PROJECT.search("**Project:**\n[[shop]]").group(1) or None)

    def testCrashBeforeCardRemoved(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t", "**Open:** o\n**Project:** notesApp\n**Decision:** d1"))
        before = self.live()
        with mock.patch.object(cards.fsUtil, "unlink", side_effect=OSError("power cut")):
            self.assertEqual(cards.archive(self.brain, NOW), 0)
        self.assertEqual(self.live(), before)  # nothing lost
        self.assertIn("10:00 · t\n", self.diary("2026-12-01"))
        self.assertEqual(cards.archive(self.brain, NOW), 1)  # second run finishes, no duplicates
        self.assertEqual(self.diary("2026-12-01").count("10:00 · t\n"), 1)
        self.assertEqual(self.read("memory/threads.md").count("### t\n"), 1)
        self.assertEqual(self.read("projects/notesApp/notesApp.md").count("d1"), 1)
        self.assertNotIn("· t\n", self.live())

    def testCrashMidArchive(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t", "**Open:** o"))
        before = self.live()
        real = cards.fsUtil.atomicWrite

        def crash(path, *a, **k):
            if Path(path).name == "threads.md":
                raise kind("killed")
            return real(path, *a, **k)
        with mock.patch.object(cards.fsUtil, "atomicWrite", crash):
            kind = PermissionError  # threads.md cannot be written: the card keeps its open work and waits
            self.assertEqual(cards.archive(self.brain, NOW), 0)
            self.assertEqual(self.live(), before)
            kind = KeyboardInterrupt
            self.assertRaises(KeyboardInterrupt, cards.archive, self.brain, NOW)
        self.assertEqual(self.live(), before)
        cards.archive(self.brain, NOW)
        self.assertEqual(self.diary("2026-12-01").count("10:00 · t\n"), 1)
        self.assertIn("### t\nStatus: open", self.read("memory/threads.md"))

    def testTwoCardsThatQuoteAWholeBlock(self):
        block = "<!-- brain:related start: written by brain, edits here are replaced -->\n## Related\n- [[shop]]\n<!-- brain:related end -->"
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), *(card("2026-12-01", t, f"- saw:\n{block}\n- {t} end") for t in ("one", "two")))
        cards.archive(self.brain, NOW)
        day = self.diary("2026-12-01")
        self.assertEqual([day.count(x) for x in ("- one end", "- two end", "[[shop]]", "<!-- brain:")], [1, 1, 2, 0], day)
        self.assertEqual(cards.archive(self.brain, NOW), 0)
        self.assertEqual(self.diary("2026-12-01"), day)

    def testTopicWithATurkishCapitalAndWordsInCode(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"),
                   card("2026-12-01", "istanbul", "```\n**Open:** an example\n```\n**Open:** ticket"))
        threads = self.brain / "memory" / "threads.md"
        threads.write_text("# Open Threads\n\n### \u0130stanbul\nStatus: going (2026-11-20)\nNext step: call\n\n## Closed\n", encoding="utf-8")
        cards.archive(self.brain, NOW)
        text = threads.read_text(encoding="utf-8")
        self.assertEqual((text.count("### "), "an example" in text), (1, False))

    def testOpenAndDecisionUnderAFenceNeverClosed(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "left open", "- ran:\n```\nls\n**Open:** ticket"))
        cards.archive(self.brain, NOW)
        self.assertIn("### left open\nStatus: open (2026-12-01)\nNext step: ticket", self.read("memory/threads.md"))

    def testTopicWithADotlessI(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "\u0131\u015f\u0131k", "**Open:** bulbs"))
        threads = self.brain / "memory" / "threads.md"
        threads.write_text("# Open Threads\n\n### I\u015f\u0131k\nStatus: going (2026-11-20)\n\n## Closed\n", encoding="utf-8")
        cards.archive(self.brain, NOW)
        self.assertEqual(threads.read_text(encoding="utf-8").count("### "), 1)

    def testTurkishNothingOpensNoTopic(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t", "**Open:** Yok."))
        cards.archive(self.brain, NOW)
        threads = self.brain / "memory" / "threads.md"
        self.assertNotIn("### t", threads.read_text(encoding="utf-8") if threads.is_file() else "")

    def testSameHeadingDifferentBodyNotLost(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t", "- first"), card("2026-12-01", "t", "- second"))
        cards.archive(self.brain, NOW)
        day = self.diary("2026-12-01")
        self.assertIn("- first", day)
        self.assertIn("- second", day)

    def testNothingOfACardIsLost(self):
        """Frontmatter, a title, text above the heading, the first of two headings: all of it is in the diary."""
        text = ("---\ntags: [web, sync]\nmood: tired\n---\n# My card\n\nWritten in a hurry.\n\n"
                "## 2026-11-30 23:50 \u00b7 first part \u00b7 abcd0001\n- before midnight\n**Open:** call Ann\n\n"
                "## 2026-12-01 00:40 \u00b7 second part \u00b7 abcd0001\n- after midnight\n```\n## not a heading\n```\n- last line\n")
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"))
        (self.folder / "session-2026-11-30-2350-claude-abcd0001.md").write_text(text, encoding="utf-8")
        (self.folder / "session-2026-12-02-1000-claude-abcd0002.md").write_text("## Notes\n- no card heading\n", encoding="utf-8")
        self.assertIn("Written in a hurry.", self.live())
        self.assertNotIn("mood", self.live())  # the context needs no frontmatter
        self.assertEqual(cards.archive(self.brain, NOW), 2)
        day = self.diary("2026-11-30")  # by the name: when it began
        self.assertEqual(day, text)
        for line in ("tags: [web, sync]", "mood: tired", "# My card", "Written in a hurry.", "- before midnight", "- after midnight",
                     "## not a heading", "- last line", "## 2026-11-30 23:50 \u00b7 first part \u00b7 abcd0001",
                     "## 2026-12-01 00:40 \u00b7 second part \u00b7 abcd0001"):
            self.assertIn(line + "\n", day)
        self.assertIn("## Notes\n- no card heading\n", self.diary("2026-12-02"))
        self.assertIn("### first part\nStatus: open (2026-12-01)\nNext step: call Ann", self.read("memory/threads.md"))

    def testTwoHeadingsArchivedOnceAfterACrash(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"))
        (self.folder / "session-2026-12-01-1000-claude-abcd0001.md").write_text(
            card("2026-12-01", "a", "- one") + card("2026-12-01", "b", "- two", time="11:00"), encoding="utf-8")
        real = Path.unlink
        with mock.patch.object(Path, "unlink", lambda p, *a, **k: real(p, *a, **k) if p.parent.name != "lastSessions" else None):
            cards.archive(self.brain, NOW)
        cards.archive(self.brain, NOW)
        self.assertEqual(self.diary("2026-12-01").count("- one"), 1)

    def testCardThatIsNotUtf8IsShownAndStays(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"))
        bad = self.folder / "session-2026-12-01-1000-claude-abcd0001.md"
        raw = "## 2026-12-01 10:00 \u00b7 a\u011fa\u00e7 \u00b7 abcd0001\n- \u0131\u015f\u0131k\n".encode("cp1254")
        bad.write_bytes(raw)
        self.assertIn("\u0131\u015f\u0131k", self.live())
        self.assertEqual(cards.archive(self.brain, NOW), 0)
        self.assertEqual(bad.read_bytes(), raw)
        bad.write_bytes(raw.decode("cp1254").encode("utf-8"))
        self.assertEqual(cards.archive(self.brain, NOW), 1)

    def testThreadUndoneByAParallelEditIsWrittenAgain(self):
        """An editor that saves its older text right after the archive's write: the card stays until all of it is there."""
        threads = self.brain / "memory" / "threads.md"
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t", "**Open:** o"))
        real, undone = cards.fsUtil.atomicWrite, []

        def undo(path, *a, **k):
            old = threads.read_bytes() if threads.is_file() else b"# Open Threads\n"
            real(path, *a, **k)
            if Path(path) == threads and not undone:
                undone.append(threads.write_bytes(old))
        with mock.patch.object(cards.fsUtil, "atomicWrite", undo):
            self.assertEqual(cards.archive(self.brain, NOW), 1)
        self.assertEqual(self.read("memory/threads.md").count("### t\n"), 1)
        self.assertEqual(len(undone), 1)

    def testNoteEditedDuringTheArchiveIsKept(self):
        """A parallel session saves threads.md between the archive's read and its write: both texts stay."""
        threads = self.brain / "memory" / "threads.md"
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t", "**Open:** o"),
                   card("2026-12-02", "notesApp", "**Decision:** d1"))
        real, edits = cards.fsUtil.holds, []

        def edited(path, text):
            if len(edits) < 3 and Path(path).name in ("threads.md", "notesApp.md"):
                edits.append(path)
                with open(path, "a", encoding="utf-8") as f:
                    f.write(f"\nparallel line {len(edits)}\n")
            return real(path, text)
        with mock.patch.object(cards.fsUtil, "holds", edited):
            self.assertEqual(cards.archive(self.brain, NOW), 2)
        both = threads.read_text(encoding="utf-8") + self.read("projects/notesApp/notesApp.md")
        for i in range(1, 4):
            self.assertEqual(both.count(f"parallel line {i}\n"), 1, i)
        self.assertEqual(both.count("### t\n"), 1)
        self.assertEqual(both.count("d1"), 1)
        self.assertEqual(self.diary("2026-12-01").count("10:00"), 1)

    def testCardChangedMeanwhile(self):  # its session rewrites the card while the archive runs
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t"))
        old = next(f for f in self.folder.glob("session-2026-12-01-*.md"))
        real = cards.fsUtil.atomicWrite

        def sessionWrites(path, *a, **k):
            real(path, *a, **k)
            if Path(path).parent.name == "diary":
                old.write_text(card("2026-12-01", "t", "- more"), encoding="utf-8")
        with mock.patch.object(cards.fsUtil, "atomicWrite", sessionWrites):
            self.assertEqual(cards.archive(self.brain, NOW), 0)
        self.assertTrue(old.is_file())  # changed: stays
        self.assertEqual(cards.archive(self.brain, NOW), 1)
        self.assertFalse(old.is_file())
        self.assertIn("- more", self.diary("2026-12-01"))

    def testOtherSessionsFilesUntouched(self):  # parallel sessions: each writes only its own file
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t"))
        mine = self.folder / "session-2026-12-13-0901-claude-aaaaaaaa.md"
        mine.write_text(card("2026-12-13", "mine", session="aaaaaaaa", time="09:01"), encoding="utf-8")
        self.assertEqual(cards.archive(self.brain, NOW), 1)
        self.assertIn("mine", mine.read_text(encoding="utf-8"))

    def testBusyLockSkips(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "t"))
        with mock.patch.object(cards.lock, "WAIT", 0.1), mock.patch.object(cards.lock.paths, "DATA_DIR", self.brain / "data"):
            with cards.lock.held(self.brain, "cards"):
                self.assertEqual(cards.archive(self.brain, NOW), 0)
            self.assertEqual(cards.archive(self.brain, NOW), 1)

    def testFenceAndFileWithoutHeading(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "code", "```\n## not a card\n```"))
        (self.folder / "session-2026-12-02-0800-codex-unknown.md").write_text("- no heading\n", encoding="utf-8")
        (self.folder / "notes.md").write_text("mine\n", encoding="utf-8")  # no card, no card name: left alone
        cards.archive(self.brain, NOW)
        self.assertIn("```\n## not a card\n```", self.diary("2026-12-01"))
        self.assertEqual("- no heading\n", self.read("diary/diary-2026-12-02-0800-codex-unknown.md"))
        self.assertTrue((self.folder / "notes.md").is_file())

    def testS09ManyCardsNewestVisible(self):  # s09: order-based archive hid the real newest cards
        self.write(*[card(f"2026-11-{d:02d}", f"old {d}", "- " + "o" * 300) for d in range(1, 10)],
                   card("2026-12-12", "yesterday", "- y"), card("2026-12-13", "today", "- t"))
        cards.archive(self.brain, NOW)
        text = self.live()
        self.assertTrue(text.startswith("## 2026-12-13 10:00 · today"))
        self.assertIn("yesterday", text)
        self.assertNotIn("old ", text)
        self.assertEqual(len(list((self.brain / "diary").glob("*.md"))), 9)

    def testGrownCardWithANewHeadingTakesItsPlace(self):
        folder, diary = self.brain / "lastSessions", self.brain / "diary"
        name = "2026-12-04-1000-claude-aaaa0001.md"
        (folder / "session-2026-12-12-1000-claude-aaaa0009.md").write_text(card("2026-12-12", "last", session="aaaa0009"), encoding="utf-8")
        for time, body in (("10:00", "- one"), ("18:00", "- one\n- two")):
            (folder / f"session-{name}").write_text(card("2026-12-04", "shop", body, "aaaa0001", time), encoding="utf-8")
            self.assertEqual(cards.archive(self.brain, NOW), 1)
        self.assertEqual([p.name for p in diary.glob("diary-*")], [f"diary-{name}"])
        self.assertIn("18:00", (diary / f"diary-{name}").read_text(encoding="utf-8"))

    def testAFileThatCannotBeWrittenHoldsOnlyItsOwnCard(self):
        folder, diary = self.brain / "lastSessions", self.brain / "diary"
        for n in (1, 2):
            (folder / f"session-2026-12-0{n}-1000-claude-aaaa000{n}.md").write_text(card(f"2026-12-0{n}", f"t{n}", f"- x\n**Open:** pay {n}", f"aaaa000{n}"), encoding="utf-8")
        (folder / "session-2026-12-12-1000-claude-aaaa0009.md").write_text(card("2026-12-12", "last", session="aaaa0009"), encoding="utf-8")
        write, refuse = cards.fsUtil.atomicWrite, "diary-2026-12-01-1000-claude-aaaa0001.md"

        def stubborn(path, *a, **k):
            if path.name == refuse:
                raise PermissionError(13, "read-only")
            return write(path, *a, **k)
        with mock.patch.object(cards.fsUtil, "atomicWrite", stubborn):
            self.assertEqual(cards.archive(self.brain, NOW), 1)
            self.assertEqual(cards.archive(self.brain, NOW), 0)
        self.assertEqual((len(list(folder.glob("*.md"))), len(list(diary.glob("*aaaa0002*")))), (2, 1))
        self.assertEqual(cards.archive(self.brain, NOW), 1)
        threads = (self.brain / "memory" / "threads.md").read_text(encoding="utf-8")
        self.assertEqual([threads.count(f"pay {n}") for n in (1, 2)], [1, 1])

    def testAgentOfANameOfItsOwnMaking(self):
        folder = self.brain / "lastSessions"
        (folder / "session-2026-12-01-claude-abcd1234.md").write_text(card("2026-12-01", "t", session="abcd1234"), encoding="utf-8")
        (folder / "session-2026-12-12-1000-claude-aaaa0009.md").write_text(card("2026-12-12", "last", session="aaaa0009"), encoding="utf-8")
        cards.archive(self.brain, NOW)
        self.assertTrue((self.brain / "diary" / "diary-2026-12-01-1000-claude-abcd1234.md").is_file())
        with mock.patch.object(cardReminder, "BRAIN", self.brain):
            self.assertTrue(cardReminder.cardWritten("abcd1234", 0))

    def testPreviewTouchesNothing(self):
        self.write(card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-12-01", "notesApp", "**Open:** o\n**Decision:** d"))
        before = self.snapshot()
        out = io.StringIO()
        with redirect_stdout(out):
            cards.run(self.brain, preview=True, now=NOW)
        self.assertEqual(self.snapshot(), before)
        text = out.getvalue()
        self.assertIn("(older day) -> diary/diary-2026-12-01-1000-unknown-unknown-4.md", text)
        self.assertIn("open -> memory/threads.md ### notesApp", text)
        self.assertIn("decision -> projects/notesApp/notesApp.md ## Decisions", text)
        self.assertIn("preview: nothing written", text)
        with redirect_stdout(io.StringIO()):
            cards.run(self.brain, now=NOW)
        self.assertNotIn("notesApp", self.live())

    def testCli(self):
        brain = Path(self.tmp.name) / "b"
        ready.brain(brain)
        for i, c in enumerate((card("2026-12-13", "x"), card("2026-12-12", "y"), card("2026-11-01", "far"))):
            (brain / "lastSessions" / f"session-{c[3:13]}-1000-claude-0000000{i}.md").write_text(c, encoding="utf-8")
        before = {p: p.read_bytes() for p in brain.rglob("*") if p.is_file()}
        r = run("cards", "--preview", "--brain", str(brain))
        self.assertIn("-> diary/diary-2026-11-01-1000-claude-00000002.md", r.stdout)
        self.assertEqual({p: p.read_bytes() for p in brain.rglob("*") if p.is_file()}, before)
        r = run("cards", "--brain", str(brain))
        self.assertIn("done", r.stdout)
        self.assertIn("nothing to move", run("cards", "--brain", str(brain)).stdout)
        self.assertIn("10:00 · far", (brain / "diary" / "diary-2026-11-01-1000-claude-00000002.md").read_text(encoding="utf-8"))


class TestSessionId(unittest.TestCase):
    def testFromHookInput(self):
        sid = "0f3c9a7e-1111-2222-3333-444455556666"
        self.assertEqual(cardReminder.session8("claude", {"session_id": sid}), "0f3c9a7e")
        self.assertEqual(cardReminder.session8("codex", {"session_id": sid}), "0f3c9a7e")
        self.assertEqual(cardReminder.session8("antigravity", {"conversationId": sid}), "0f3c9a7e")

    def testUnknown(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": ""}):
            self.assertEqual(cardReminder.session8("claude", {}), cards.UNKNOWN_SESSION)
        self.assertEqual(cardReminder.session8("codex", {"session_id": "<>"}), cards.UNKNOWN_SESSION)
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "feedbeef-aa"}):
            self.assertEqual(cardReminder.session8("claude", {}), "feedbeef")

    def testContextLine(self):
        with tempfile.TemporaryDirectory() as t:
            out = context.build(Path(t), datetime(2026, 12, 13, 9, 0), session="ab12cd34")
            self.assertIn("Now: 2026-12-13 09:00\nSession: ab12cd34\n", out)
            self.assertIn("Session: -------- (unknown)", context.build(Path(t), session=cards.UNKNOWN_SESSION))
            self.assertNotIn("Session:", context.build(Path(t)))

    def testReminderNamesSession(self):
        self.assertIn("· ab12cd34`", cardReminder.reason("ab12cd34"))
        self.assertIn("only made a plan", cardReminder.reason())

    def testCardPath(self):
        with tempfile.TemporaryDirectory() as t:
            brain = Path(t)
            (brain / "lastSessions").mkdir()
            when = datetime(2026, 12, 13, 14, 30)
            self.assertEqual(cards.cardPath(brain, "codex", "ab12cd34", when).name, "session-2026-12-13-1430-codex-ab12cd34.md")
            (brain / "lastSessions" / "session-2026-12-12-0900-codex-ab12cd34.md").write_text("x")
            self.assertEqual(cards.cardPath(brain, "codex", "ab12cd34", when).name, "session-2026-12-12-0900-codex-ab12cd34.md")
            self.assertEqual(cards.cardPath(brain, "claude", "ab12cd34", when).name, "session-2026-12-13-1430-claude-ab12cd34.md")
            first = cards.cardPath(brain, "claude", cards.UNKNOWN_SESSION, when)
            self.assertEqual(first.name, "session-2026-12-13-1430-claude-unknown.md")
            first.write_text("x")
            self.assertEqual(cards.cardPath(brain, "claude", cards.UNKNOWN_SESSION, when).name,
                             "session-2026-12-13-1430-claude-unknown-2.md")

    def testHookPrintsSession(self):
        with tempfile.TemporaryDirectory() as t:
            brain, data = Path(t) / "brain", str(Path(t) / "data")
            ready.brain(brain)
            env = {**os.environ, "LOCALAPPDATA": data}
            env.pop("BRAIN_SKIP", None)
            r = subprocess.run([sys.executable, "-I", str(brain / ".brain" / "hooks" / "sessionStart.py")], cwd=brain,
                               input=b'{"session_id": "9a8b7c6d-0000"}', capture_output=True, env=env, timeout=60)
            self.assertIn(b"Session: 9a8b7c6d\n", r.stdout)
            self.assertRegex(r.stdout.decode("utf-8"), r"Card: lastSessions/session-\d{4}-\d\d-\d\d-\d{4}-claude-9a8b7c6d\.md\n")

class TestHeadingInCode(unittest.TestCase):
    def testCardStillLoads(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / cards.DIR).mkdir()
            (Path(tmp) / cards.DIR / "x.md").write_text("```\n## 2026-12-13 14:05 · a · ab12cd34\n```\n", encoding="utf-8")
            self.assertEqual([c["info"]["date"] for c in cards.load(Path(tmp))], ["2026-12-13"])


class TestTwoHeadings(unittest.TestCase):
    def testNewestHeadingCounts(self):  # a session that goes on the next day adds a heading below
        with tempfile.TemporaryDirectory() as t:
            brain = Path(t)
            (brain / "lastSessions").mkdir()
            file = brain / "lastSessions" / "session-2026-12-08-1000-claude-abcd0001.md"
            file.write_text("## 2026-12-08 10:00 \u00b7 one \u00b7 abcd0001\n- a\n\n"
                            "## 2026-12-10 09:00 \u00b7 two \u00b7 abcd0001\n- b\n", encoding="utf-8")
            (brain / "lastSessions" / "session-2026-12-09-1000-claude-abcd0002.md").write_text(
                "## 2026-12-09 10:00 \u00b7 other \u00b7 abcd0002\n- c\n", encoding="utf-8")
            self.assertEqual(cards.archive(brain, datetime(2026, 12, 10, 12, 0)), 0)
            self.assertTrue(file.is_file())
            self.assertEqual(cards.archive(brain, datetime(2026, 12, 12, 12, 0)), 1)
            self.assertEqual(cards.archive(brain, datetime(2026, 12, 12, 12, 0)), 0)


if __name__ == "__main__":
    unittest.main()
