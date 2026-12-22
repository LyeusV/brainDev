"""core/names.py: day note names, the kind of a new note, unused names."""

import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        with tempfile.TemporaryDirectory() as tmp:
            path = names.fresh(Path(tmp), "note")
            self.assertEqual(path.parent, Path(tmp))
            self.assertTrue(names.ID_NAME.match(path.name), path.name)
            self.assertFalse(path.exists())  # only a name
            (Path(tmp) / "task-aaaaaaaa.md").write_text("x")
            with mock.patch.object(names, "newId", side_effect=["aaaaaaaa", "bbbbbbbb", "cccccccc"]):
                got = names.fresh(Path(tmp), "task", taken=lambda p: "bbbbbbbb" in p.name)
            self.assertEqual(got.name, "task-cccccccc.md")
            with mock.patch.object(names, "newId", return_value="aaaaaaaa"), self.assertRaises(RuntimeError):
                names.fresh(Path(tmp), "task")
            self.assertTrue(re.fullmatch(r"[a-z0-9]{8}", names.newId()))


class TestTitle(unittest.TestCase):
    def testRule(self):
        t = names.title
        self.assertEqual(t("plan-2026-12-22", "# 2026-12-22\n"), "plan-2026-12-22")
        self.assertEqual(t("threads", "# Open Threads\n"), "threads")
        self.assertEqual(t("note-abcd1234", "text\n# Real\n"), "Real")
        self.assertEqual(t("capture-abcd1234", "---\r\ntype: capture\r\n---\r\n# A link\r\n"), "A link")
        self.assertEqual(t("note-abcd1234", "---\ntitle: 'Front'\n---\n# Other\n"), "Front")
        self.assertEqual(t("note-abcd1234", "```\n# comment\n```\ntext"), "note-abcd1234")
        self.assertEqual(t("note-abcd1234", "#tag\n#\n"), "note-abcd1234")


if __name__ == "__main__":
    unittest.main()
