"""trash / restore / trash empty, and old session cards moving to diary/."""

import contextlib
import io
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from tests import ready
from tests.helpers import run


from memory import cards  # noqa: E402
from trash import trash  # noqa: E402


class TestTrash(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        ready.brain(self.brain)
        self.note = self.brain / "resources" / "topic" / "a.md"
        self.note.parent.mkdir()
        self.note.write_text(encoding="utf-8", data="a")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *args):
        return run(*args, "--brain", str(self.brain))

    def testTrashAndRestore(self):
        r = self.cli("trash", "resources/topic/a.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.note.exists())
        trashed = list((self.brain / "trash").rglob("a.md"))
        self.assertEqual(len(trashed), 1)
        self.assertRegex(trashed[0].relative_to(self.brain).as_posix(),
                         r"^trash/\d{4}-\d{2}-\d{2}-\d{4}/resources/topic/a\.md$")
        self.assertIn("resources/topic/a.md", self.cli("restore").stdout)
        r = self.cli("restore", "resources/topic/a.md")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.note.read_text(encoding="utf-8"), "a")
        self.assertFalse((self.brain / "trash").exists())

    def testTheListNamesNoPrivateFile(self):
        note = self.brain / "private" / "bankName.md"
        note.parent.mkdir(exist_ok=True)
        note.write_text("x", encoding="utf-8")
        self.cli("trash", "private/bankName.md", "resources/topic/a.md")
        out = self.cli("restore").stdout
        self.assertIn("resources/topic/a.md", out)
        self.assertIn("(and 1 files of private/", out)
        self.assertNotIn("bankName", out)
        self.assertEqual(self.cli("restore", "private/bankName.md").returncode, 0)
        self.assertTrue(note.is_file())
        shop = self.brain / "projects" / "shop" / "private" / "bankName.md"
        shop.parent.mkdir(parents=True)
        shop.write_text("x", encoding="utf-8")
        self.cli("trash", "projects/shop")
        self.assertEqual(self.cli("restore", "projects/shop").stdout, "restored a file in private/\n")
        self.assertTrue(shop.is_file())

    def testAFolderWithASlashAtItsEnd(self):
        self.assertEqual(self.cli("trash", "resources/topic/").returncode, 0)
        r = self.cli("restore", "resources/topic/")
        self.assertEqual((r.returncode, self.note.read_text(encoding="utf-8")), (0, "a"), r.stderr)

    def testHeldAndMissing(self):
        """One line for the user, never a traceback; the others still go."""
        for n in "bc":
            (self.note.parent / f"{n}.md").write_text(n, encoding="utf-8")
        r = self.cli("trash", "resources/topic/a.md", "resources/topic/none.md", "resources/topic/c.md")
        self.assertEqual((r.returncode, [p.name for p in self.note.parent.iterdir()]), (1, ["b.md"]))
        self.assertIn("none.md does not exist", r.stderr)
        r = run("trash", "empty", "--brain", str(self.brain), input="")
        self.assertEqual((r.returncode, "nothing deleted" in r.stdout, r.stderr), (0, True, ""))
        if sys.platform == "win32":
            held = next((self.brain / "trash").rglob("a.md"))
            with open(held, encoding="utf-8"):
                r = self.cli("trash", "empty", "--yes")
                self.assertEqual((r.returncode, "deleted 1 files" in r.stdout, "Traceback" in r.stderr, held.exists()), (1, True, False, True))
                r = self.cli("restore", "resources/topic/a.md")
                self.assertEqual((r.returncode, "Traceback" in r.stderr), (1, False))
        r = self.cli("trash", "empty", "--yes")
        self.assertEqual((r.returncode, (self.brain / "trash").exists()), (0, False))
        (self.brain / "diary" / "diary-2026-01-01.md").write_bytes(b"\xfe\xfd")
        for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
            (self.brain / "lastSessions" / f"session-{day}-1000-claude-abcdef12.md").write_text(f"## {day} 10:00 · x · abcdef12\n", encoding="utf-8")
        r = self.cli("cards")
        self.assertEqual((r.returncode, "not UTF-8" in r.stderr, "Traceback" in r.stderr), (1, True, False))

    def testRestoreNeverOverwrites(self):
        self.cli("trash", "resources/topic/a.md")
        self.note.write_text(encoding="utf-8", data="new")
        r = self.cli("restore", "resources/topic/a.md")
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.note.read_text(encoding="utf-8"), "new")
        self.assertTrue(list((self.brain / "trash").rglob("a.md")))

    def testRefusesSystemAndMemory(self):
        for path in ["memory/profile.md", "AGENTS.md", ".brain/brain.py", "../outside.md"]:
            r = self.cli("trash", path)
            self.assertNotEqual(r.returncode, 0, path)
        self.assertTrue((self.brain / "memory" / "profile.md").exists())

    def testEmptyNeedsYes(self):
        self.cli("trash", "resources/topic")
        r = run("trash", "empty", "--brain", str(self.brain), input="no\n")
        self.assertTrue((self.brain / "trash").exists())
        r = self.cli("trash", "empty", "--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.brain / "trash").exists())

    def testWhatComesWhileItAsksStays(self):
        """`brain trash empty` waits for "yes"; the web or another session puts a note into the trash meanwhile."""
        self.cli("trash", "resources/topic/a.md")
        late = self.brain / "trash" / "2026-12-23-0900" / "inbox" / "late.md"

        def answer(_):
            late.parent.mkdir(parents=True)
            late.write_text("late", encoding="utf-8")
            return "yes"
        with mock.patch("builtins.input", answer), contextlib.redirect_stdout(io.StringIO()) as out:
            trash.empty(self.brain, False)
        self.assertIn("deleted 1 files", out.getvalue())
        self.assertEqual([p.name for p in (self.brain / "trash").rglob("*") if p.is_file()], ["late.md"])

    def testDoctorAndContextSkipTrash(self):
        (self.brain / "resources" / "topic" / "b.md").write_text(encoding="utf-8", data="[[gone]]")
        self.cli("trash", "resources/topic/b.md")
        r = self.cli("doctor")
        self.assertNotIn("gone", r.stdout)

    def testEmptyWithAVeryLongPath(self):
        from core import fsUtil  # noqa: PLC0415
        deep = self.brain / "trash" / "2026-01-01-0000" / Path(*["d" * 60] * 5)
        Path(fsUtil.longPath(deep)).mkdir(parents=True)
        Path(fsUtil.longPath(deep), "x.md").write_text("x")
        r = self.cli("trash", "empty", "--yes")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.brain / "trash").exists())


class TestCards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        (self.brain / "memory").mkdir()
        (self.brain / "diary").mkdir()
        (self.brain / "lastSessions").mkdir()
        for d in range(9, 2, -1):
            (self.brain / "lastSessions" / f"session-2026-12-{d:02d}-1000-claude-unknown.md").write_text(
                f"## 2026-12-{d:02d} 10:00 · task {d}\n- done: x{d}\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def testOldCardsMoveToDiary(self):
        (self.brain / "diary" / "diary-2026-12-03.md").write_text(encoding="utf-8", data="# 2026-12-03\n\n## Plan\n- [ ] a\n\n## Notes\nn\n")
        moved = cards.archive(self.brain, datetime(2026, 12, 10))
        self.assertEqual(moved, 6)  # by date: only the last working day (2026-12-09) stays
        text = cards.liveText(self.brain)[1]
        self.assertTrue(text.startswith("## 2026-12-09"))
        self.assertEqual(text.count("## "), 1)
        self.assertNotIn("task 4", text)
        day3 = (self.brain / "diary" / "diary-2026-12-03.md").read_text(encoding="utf-8")
        self.assertIn("## Plan\n- [ ] a", day3)
        self.assertIn("## Sessions\n### 10:00 · task 3\n- done: x3", day3)
        day4 = (self.brain / "diary" / "diary-2026-12-04.md").read_text(encoding="utf-8")
        self.assertTrue(day4.startswith("# 2026-12-04\n\n## Sessions\n### 10:00 · task 4"))
        self.assertEqual(cards.archive(self.brain), 0)

    def testSessionsSectionKeepsLaterSections(self):
        (self.brain / "diary" / "diary-2026-12-03.md").write_text(encoding="utf-8", data="# d\n\n## Sessions\n### old\n\n## Review\nr\n")
        (self.brain / "diary" / "diary-2026-12-04.md").write_text(encoding="utf-8", data="# d\n")
        cards.archive(self.brain)
        day3 = (self.brain / "diary" / "diary-2026-12-03.md").read_text(encoding="utf-8")
        self.assertIn("### old\n### 10:00 · task 3\n- done: x3\n\n## Review\nr", day3)


if __name__ == "__main__":
    unittest.main()
