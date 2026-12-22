"""install/renameDays.py: the 0.15.0 file names, their links, deploy and doctor on an old-layout brain."""

import json
import os
import subprocess
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from tests.helpers import run


from core import names  # noqa: E402
from doctor import doctor  # noqa: E402
from install import manifest, renameDays  # noqa: E402

CARD = "2026-12-21-0900-claude-abcd1234.md"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        self.data = str(self.root / "data")
        r = run("init", str(self.brain), data=self.data)
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text="x\n"):
        p = self.brain / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))

    def read(self, rel):
        return (self.brain / rel).read_text(encoding="utf-8")

    def has(self, rel):
        return (self.brain / rel).is_file()

    def oldFiles(self):
        self.write("plans/2026-12-21.md", "# 2026-12-21\n- [ ] a\n")
        self.write("diary/2026-12-22.md", "# 2026-12-22\n\n## Sessions\n")
        self.write(f"lastSessions/{CARD}", "## 2026-12-21 09:00 · t · abcd1234\n- x\n")


class TestRenameDays(Base):
    def testRenamesAllThreeKinds(self):
        self.oldFiles()
        self.assertEqual(len(renameDays.plan(self.brain)), 3)
        out = renameDays.run(self.brain)
        self.assertEqual(len([line for line in out if line.startswith("renamed ")]), 3, out)
        for old, new in (("plans/2026-12-21.md", "plans/plan-2026-12-21.md"),
                         ("diary/2026-12-22.md", "diary/diary-2026-12-22.md"),
                         (f"lastSessions/{CARD}", f"lastSessions/session-{CARD}")):
            self.assertFalse(self.has(old), old)
            self.assertTrue(self.has(new), new)

    def testRewritesLinks(self):
        self.oldFiles()
        self.write("notes/links.md",
                   "[[2026-12-21]]\n[[plans/2026-12-21]]\n[[plans/2026-12-21|alias]]\n[[diary/2026-12-22#Sessions]]\n"
                   "[t](plans/2026-12-21.md)\n![[2026-12-22]]\n[web](https://example.com/2026-12-21.md)\n")
        self.write("projects/web/web.md", "[up](../../plans/2026-12-21.md#Plan) [a](<../../diary/2026-12-22.md>)\n")
        out = renameDays.run(self.brain)
        self.assertIn("links fixed: notes/links.md", out)
        self.assertEqual(self.read("notes/links.md"),
                         "[[plan-2026-12-21]]\n[[plans/plan-2026-12-21]]\n[[plans/plan-2026-12-21|alias]]\n"
                         "[[diary/diary-2026-12-22#Sessions]]\n[t](plans/plan-2026-12-21.md)\n![[diary-2026-12-22]]\n"
                         "[web](https://example.com/2026-12-21.md)\n")
        self.assertEqual(self.read("projects/web/web.md"),
                         "[up](../../plans/plan-2026-12-21.md#Plan) [a](<../../diary/diary-2026-12-22.md>)\n")

    def testLinksInCodeAreLeft(self):
        self.oldFiles()
        code = "`[[2026-12-21]]`\n\n```\n[[plans/2026-12-21]]\n[t](plans/2026-12-21.md)\n```\n"
        self.write("notes/code.md", code + "\n[[2026-12-21]]\n")
        renameDays.run(self.brain)
        self.assertEqual(self.read("notes/code.md"), code + "\n[[plan-2026-12-21]]\n")

    def testBareDayLinkMeansThePlan(self):
        self.write("plans/2026-12-23.md", "# 2026-12-23\n")
        self.write("diary/2026-12-23.md", "# 2026-12-23\n")
        self.write("notes/day.md", "[[2026-12-23]] and [[diary/2026-12-23]]\n")
        renameDays.run(self.brain)
        self.assertEqual(self.read("notes/day.md"), "[[plan-2026-12-23]] and [[diary/diary-2026-12-23]]\n")

    def testMergesWhenTheNewNameExists(self):
        self.write("plans/plan-2026-12-21.md", "# 2026-12-21\n- [ ] new\n")
        self.write("plans/2026-12-21.md", "# 2026-12-21\n- [ ] old\n")
        out = renameDays.run(self.brain)
        self.assertTrue(any(line.startswith("merged plans/2026-12-21.md") for line in out), out)
        self.assertEqual(self.read("plans/plan-2026-12-21.md"), "# 2026-12-21\n- [ ] new\n\n- [ ] old\n")
        self.assertFalse(self.has("plans/2026-12-21.md"))
        kept = list((self.brain / "trash").rglob("2026-12-21.md"))
        self.assertEqual([p.read_text(encoding="utf-8") for p in kept], ["# 2026-12-21\n- [ ] old\n"])

    def testSecondRunDoesNothing(self):
        self.oldFiles()
        self.write("notes/links.md", "[[2026-12-21]]\n")
        renameDays.run(self.brain)
        before = {p: p.read_bytes() for p in self.brain.rglob("*") if p.is_file() and p.suffix == ".md"}
        self.assertEqual(renameDays.plan(self.brain), [])
        self.assertEqual(renameDays.run(self.brain), [])
        self.assertEqual(before, {p: p.read_bytes() for p in self.brain.rglob("*")
                                  if p.is_file() and p.suffix == ".md"})

    def testOtherNotesKeepTheirNames(self):
        self.write("notes/2026-12-21.md", "mine\n")
        self.write("resources/2026-12-20.md", "[[notes/2026-12-21]]\n")
        self.write("plans/sub/2026-12-21.md", "sub\n")
        self.write("plans/trip2026-12-21.md", "trip\n")
        self.write("lastSessions/myNotes.md", "note\n")
        self.assertEqual(renameDays.run(self.brain), [])
        for rel in ("notes/2026-12-21.md", "resources/2026-12-20.md", "plans/sub/2026-12-21.md",
                    "plans/trip2026-12-21.md", "lastSessions/myNotes.md"):
            self.assertTrue(self.has(rel), rel)


class TestRandomNames(Base):
    def random(self):
        for rel, day in (("notes/note-rdfmmzoi.md", 21), ("notes/note-6kfp6ndu.md", 22), ("notes/note-abcd1234.md", 22),
                         ("private/private-aaaa1111.md", 20), ("projects/web/task-dddd4444.md", 22), ("tasks/task-eeee5555.md", 22)):
            self.write(rel, f"{rel}\n")
            at = datetime(2026, 12, day, 9 + len(rel) % 7, 30).timestamp()
            os.utime(self.brain / rel, (at, at))
        self.write("notes/links.md", "[[note-rdfmmzoi]] [[tasks/task-eeee5555|t]] [x](note-6kfp6ndu.md)\n")

    def testByTheDayTheyWereMade(self):
        self.random()
        before = sorted(p.read_text(encoding="utf-8") for p in self.brain.rglob("*.md") if names.RANDOM_NAME.match(p.name))
        renameDays.run(self.brain, ids=True)
        self.assertTrue(self.has("notes/note-2026-12-21.md"))
        self.assertTrue(self.has("notes/note-2026-12-22.md"))
        self.assertTrue(self.has("private/private-2026-12-20.md"))
        after = [p for p in self.brain.rglob("*.md") if names.MADE_NAME.match(p.name)]
        self.assertEqual(sorted(p.read_text(encoding="utf-8") for p in after), before)  # every text is still there
        self.assertEqual(len({p.name for p in after}), len(before))  # and every name is used once
        self.assertFalse([p for p in after if names.RANDOM_NAME.match(p.name)])
        links = self.read("notes/links.md")
        self.assertIn("[[note-2026-12-21]]", links)
        self.assertRegex(links, r"\[\[tasks/task-2026-12-22(-\d{4})?\|t\]\] \[x\]\(note-2026-12-22(-\d{4})?\.md\)")
        self.assertEqual(renameDays.run(self.brain, ids=True), [])

    def testDateFromGit(self):  # on the other machine the file is as young as its pull
        self.write("notes/note-rdfmmzoi.md", "x\n")
        env = {**os.environ, "GIT_AUTHOR_DATE": "2026-12-19T12:00:00", "GIT_COMMITTER_DATE": "2026-12-19T12:00:00"}
        for args in (["init", "-q"], ["add", "notes"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(self.brain), *args], check=True, env=env, capture_output=True)
        renameDays.run(self.brain, ids=True)
        self.assertTrue(self.has("notes/note-2026-12-19.md"))

    def testOnlyBrainsThatMadeThem(self):
        self.write("notes/note-shopping.md", "mine\n")
        meta = self.brain / ".brain" / manifest.FILE
        for fmt, kept in ((2, True), (manifest.FORMAT, True), (3, False)):
            data = json.loads(meta.read_text(encoding="utf-8"))
            data["format"] = fmt
            meta.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual("note-shopping" not in run("deploy", str(self.brain), "--check", data=self.data).stdout, kept, fmt)
            if kept:
                self.assertEqual(run("deploy", str(self.brain), data=self.data).returncode, 0)
                self.assertTrue(self.has("notes/note-shopping.md"))


class TestOldBrain(Base):
    def testDeployRenamesAndWritesFormat(self):
        self.oldFiles()
        self.write("notes/links.md", "[[plans/2026-12-21]]\n")
        meta = self.brain / ".brain" / manifest.FILE
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["format"] = 2
        meta.write_text(json.dumps(data), encoding="utf-8")
        check = run("deploy", str(self.brain), "--check", data=self.data)
        self.assertIn("rename plans/2026-12-21.md -> plans/plan-2026-12-21.md", check.stdout)
        self.assertTrue(self.has("plans/2026-12-21.md"))  # --check writes nothing
        r = run("deploy", str(self.brain), data=self.data)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("backup: ", r.stdout)
        self.assertTrue(self.has("plans/plan-2026-12-21.md"))
        self.assertTrue(self.has("diary/diary-2026-12-22.md"))
        self.assertTrue(self.has(f"lastSessions/session-{CARD}"))
        self.assertEqual(self.read("notes/links.md"), "[[plans/plan-2026-12-21]]\n")
        self.assertEqual(manifest.brainFormat(self.brain), manifest.FORMAT)
        self.assertIn("already up to date", run("deploy", str(self.brain), data=self.data).stdout)

    def testDoctorReportsAndFixes(self):
        doctor.LINKS_FILE = self.root / "links.json"
        self.oldFiles()
        self.write("notes/links.md", "[[plans/2026-12-21]]\n")
        found = doctor.check(self.brain, False, date(2026, 12, 23))
        self.assertTrue(any(lv == "fixable" and "3 files with the old name" in m for lv, m in found), found)
        self.assertFalse([m for _, m in found if "note not named" in m])
        self.assertTrue(self.has("plans/2026-12-21.md"))
        fixed = doctor.check(self.brain, True, date(2026, 12, 23))
        self.assertTrue(any(lv == "fixed" and "old name" in m for lv, m in fixed), fixed)
        self.assertFalse([f for f in fixed if f[0] == "error"], fixed)
        self.assertTrue(self.has("plans/plan-2026-12-21.md"))
        self.assertFalse(self.has("plans/2026-12-21.md"))
        again = doctor.check(self.brain, False, date(2026, 12, 23))
        self.assertFalse([m for _, m in again if "old name" in m or "broken link" in m], again)


if __name__ == "__main__":
    unittest.main()
