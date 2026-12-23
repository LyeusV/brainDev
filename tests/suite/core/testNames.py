"""core/names.py: day note names, the kind of a new note, unused names."""

import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

from tests import helpers  # noqa: F401  (runtime/ on the path)

from core import names  # noqa: E402


class TestNames(unittest.TestCase):
    def testDayOf(self):
        self.assertEqual(names.dayOf("plan-2026-12-22.md"), "2026-12-22")
        self.assertEqual(names.dayOf("diary-2026-12-22.md"), "2026-12-22")
        self.assertEqual(names.dayOf("plan-2026-12-22.md", "plans"), "2026-12-22")
        for name, folder in (("plan-2026-12-22.md", "diary"), ("diary-2026-12-22.md", "plans"),
                             ("plan-2026-12-22.md", "notes"), ("2026-12-22.md", None),
                             ("note-2026-12-22.md", None), ("plan-2026-12-22.txt", None),
                             ("plan-2026-12-22-b.md", None)):
            self.assertIsNone(names.dayOf(name, folder), (name, folder))

    def testDayRel(self):
        self.assertEqual(names.dayRel("plans", "2026-12-22"), "plans/plan-2026-12-22.md")
        self.assertEqual(names.dayRel("diary", "2026-12-22"), "diary/diary-2026-12-22.md")
        self.assertEqual(names.dayLink("plans", "2026-12-22"), "[[plans/plan-2026-12-22]]")

    def testKindFor(self):
        for folder, kind in (("", "note"), ("notes", "note"), ("inbox", "note"), ("projects/web", "note"),
                             ("tasks", "task"), ("tasks/sub", "task"), ("private", "private"),
                             ("projects/web/private", "private"), ("projects\\web\\private", "private"),
                             ("tasks/private", "private"), ("areas/tasks", "note")):
            self.assertEqual(names.kindFor(folder), kind, folder)

    def testFresh(self):
        made = datetime(2026, 12, 23, 14, 5)
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp)
            folder = brain / "notes"
            for d in ("notes", "tasks", "projects/web", "inbox/.raw"):
                (brain / d).mkdir(parents=True)
            got = []
            for _ in range(4):
                path = names.fresh(folder, "note", brain, made)
                self.assertFalse(path.exists())  # only a name
                self.assertTrue(names.MADE_NAME.match(path.name), path.name)
                path.write_text("x")
                got.append(path.name)
            self.assertEqual(got, ["note-2026-12-23.md", "note-2026-12-23-1405.md", "note-2026-12-23-1405-2.md", "note-2026-12-23-1405-3.md"])
            # one name in the whole brain: a [[link]] means one note, and a task can move between projects
            (brain / "projects/web/task-2026-12-23.md").write_text("x")
            self.assertEqual(names.fresh(brain / "tasks", "task", brain, made).name, "task-2026-12-23-1405.md")
            (brain / "inbox/.raw/capture-2026-12-23.md").write_text("x")
            self.assertEqual(names.fresh(brain / "inbox", "capture", brain, made).name, "capture-2026-12-23-1405.md")
            self.assertNotIn("diary-2026-12-23.md", names.used(brain))

    def testClaimAtTheSameMoment(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp)
            (brain / "inbox").mkdir()
            with ThreadPoolExecutor(8) as pool:
                got = list(pool.map(lambda _: names.claim(brain / "inbox", "capture", brain).name, range(24)))
            self.assertEqual(len(set(got)), 24)

    def testMadeName(self):
        for name in ("note-2026-12-23.md", "task-2026-12-23-1405.md", "capture-2026-12-23-1405-2.md"):
            self.assertTrue(names.MADE_NAME.match(name), name)
        for name in ("plan-2026-12-23.md", "note-tea.md", "note-shopping.md", "tryMobile.md", "note-2026-12-23-tea.md"):
            self.assertFalse(names.MADE_NAME.match(name), name)

    def testUsedInAnyFolder(self):  # [[note-2026-12-23]] must mean one note, also when one was filed deep
        made = datetime(2026, 12, 23, 14, 5)
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp)
            for d in ("notes", "areas/home/garden", "trash/2026-12-23-1000/notes"):
                (brain / d).mkdir(parents=True)
            (brain / "trash" / "2026-12-23-1000" / "notes" / "note-2026-12-23.md").touch()
            self.assertEqual(names.fresh(brain / "notes", "note", brain, made).name, "note-2026-12-23.md")
            (brain / "areas" / "home" / "garden" / "note-2026-12-23.md").touch()
            self.assertEqual(names.fresh(brain / "notes", "note", brain, made).name, "note-2026-12-23-1405.md")


if __name__ == "__main__":
    unittest.main()
