"""Two machines change the same notes: nothing written is lost and sync never stops. Real git, two clones."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from tests import helpers
from tests.suite.sync.testSync import SyncCase, git, read, write

from core.sections import BLOCKS
from sync import drive, hooks, merge, oldRebase, sync
from trash import trash

PLAN = "plans/plan-2026-12-22.md"


def plan(*items: str, notes: str = "") -> str:
    return "# 2026-12-22\n\n## Plan\n" + "".join(f"{i}\n" for i in items) + "\n## Notes\n" + notes


class Two(SyncCase):
    def share(self, rel: str, text: str) -> None:
        write(self.a, rel, text)
        sync.syncNow(self.a)
        sync.syncNow(self.b)

    def meet(self, clean: bool = True) -> None:
        """pc first, then the server, then pc again; both end with the same notes and nothing waits."""
        for brain in (self.a, self.b, self.a):
            self.assertIn(sync.tick(brain), ("ok", "pushed"), sync.state(brain).get("lastError"))
        self.assertEqual(git(self.a, "rev-parse", "HEAD^{tree}"), git(self.b, "rev-parse", "HEAD^{tree}"))
        for brain in (self.a, self.b) if clean else ():
            self.assertEqual(git(brain, "status", "--porcelain"), "")


class TestDeletes(Two):
    def testBothTrashTheSameNoteAndSyncGoesOn(self):
        self.share("notes/x.md", "hello\nworld\n")
        trash.moveOne(self.a, self.a / "notes/x.md", "2026-12-22-1000")
        trash.moveOne(self.b, self.b / "notes/x.md", "2026-12-22-1001")
        self.meet()
        self.assertFalse((self.a / "notes/x.md").exists())
        self.assertTrue((self.a / "trash/2026-12-22-1000/notes/x.md").is_file())
        write(self.b, "notes/later.md", "still syncs\n")
        self.meet()
        self.assertEqual(read(self.a, "notes/later.md"), "still syncs\n")

    def testTrashDoesNotSwallowTheOtherSidesEdit(self):
        for one, two in ((self.a, self.b), (self.b, self.a)):
            rel = f"notes/{one.name}.md"
            self.share(rel, "l1\nl2\nl3\nl4\nl5\n")
            trash.moveOne(one, one / rel, "2026-12-22-1000")
            write(two, rel, "l1\nl2\nl3\nl4\nl5\nEDIT\n")
            self.meet()
            self.assertEqual(read(self.a, rel), "l1\nl2\nl3\nl4\nl5\nEDIT\n", one.name)
            self.assertEqual(read(self.a, f"trash/2026-12-22-1000/{rel}"), "l1\nl2\nl3\nl4\nl5\n")

    def testEditFollowsAMovedNote(self):
        for one, two in ((self.a, self.b), (self.b, self.a)):
            rel, new = f"tasks/task-{one.name}.md", f"projects/p/task-{one.name}.md"
            self.share(rel, "---\nproject:\n---\n# t\n\n1\n2\n3\n4\nend\n")
            (one / "projects/p").mkdir(parents=True, exist_ok=True)
            (one / rel).rename(one / new)
            write(one, new, read(one, new).replace("project:", "project: p"))
            write(two, rel, read(two, rel) + "EDIT\n")
            self.meet()
            self.assertFalse((self.a / rel).exists(), one.name)
            self.assertEqual(read(self.a, new), "---\nproject: p\n---\n# t\n\n1\n2\n3\n4\nend\nEDIT\n")
            self.assertEqual(list(self.a.rglob("*.conflict-*")), [])

    def testAnotherNoteOfTheSameNameIsNoMove(self):
        for old, new, text in (("projects/a/sessionLog.md", "projects/b/sessionLog.md", "log of b\n"),
                               ("private/plan.md", "notes/plan.md", "1\n2\n3\n")):  # private text goes nowhere else
            self.share(old, "1\n2\n3\n")
            (self.a / old).unlink()
            write(self.a, new, text)
            write(self.b, old, "1\n2\n3\nEDIT\n")
            self.meet()
            self.assertEqual((read(self.a, old), read(self.a, new)), ("1\n2\n3\nEDIT\n", text))
            self.assertEqual(list(self.a.rglob("*.conflict-*")), [])

    def testBothMoveTheSameNoteElsewhere(self):
        self.share("notes/x.md", "x\n")
        for brain, where in ((self.a, "areas"), (self.b, "projects")):
            (brain / where).mkdir()
            (brain / "notes/x.md").rename(brain / where / "x.md")
        self.meet()
        self.assertTrue((self.a / "areas/x.md").is_file() and (self.a / "projects/x.md").is_file())


class TestPlans(Two):
    def both(self, base: str, pc: str, server: str, rel: str = PLAN) -> str:
        self.share(rel, base)
        write(self.a, rel, pc)
        write(self.b, rel, server)
        self.meet()
        self.assertEqual(list(self.a.rglob("*.conflict-*")), [])
        return read(self.a, rel)

    def testTickAndNewItem(self):
        self.assertEqual(self.both(plan("- [ ] milk"), plan("- [x] milk"), plan("- [ ] milk", "- [ ] bread")),
                         plan("- [x] milk", "- [ ] bread"))

    def testDeletedItemStaysDeleted(self):
        self.assertEqual(self.both(plan("- [ ] A", "- [ ] B"), plan("- [ ] B"), plan("- [ ] A", "- [x] B")), plan("- [x] B"))

    def testDeletedButChangedItemStays(self):
        self.assertEqual(self.both(plan("- [ ] A", "- [ ] B"), plan("- [ ] B"), plan("- [ ] A", "  important", "- [ ] B")),
                         plan("- [ ] A", "  important", "- [ ] B"))

    def testBothMakeTheDaysPlan(self):
        write(self.a, PLAN, plan("- [ ] pc"))
        write(self.b, PLAN, plan("- [ ] phone"))
        self.meet()
        self.assertEqual(sorted(x for x in read(self.a, PLAN).splitlines() if x.startswith("- ")), ["- [ ] pc", "- [ ] phone"])
        self.assertEqual(read(self.a, PLAN).count("## Plan"), 1)

    def testDiaryLineChangedAndLineAdded(self):
        got = self.both("# d\n\n## Done\n- one\n", "# d\n\n## Done\n- one, better\n", "# d\n\n## Done\n- one\n- two\n",
                        "diary/diary-2026-12-22.md")
        self.assertEqual(got, "# d\n\n## Done\n- one, better\n- two\n")


class TestBrainsBlocks(Two):
    def note(self, text: str, *links: str) -> str:
        start, end = BLOCKS["related"]
        return text + (f"\n{start}\n## Related\n" + "".join(f"- [[{x}]]\n" for x in links) + f"{end}\n" if links else "")

    def testDifferentBlocksAreNoConflict(self):
        for rel, old, a, b, both in (("projects/p/p.md", "1\n2\n3\n4\n5\n", "A\n2\n3\n4\n5\n", "1\n2\n3\n4\nB\n", "A\n2\n3\n4\nB\n"),
                                     (PLAN, plan("- [ ] x"), plan("- [x] x"), plan("- [ ] x", "- [ ] y"), plan("- [x] x", "- [ ] y"))):
            self.share(rel, self.note(old, "one"))
            write(self.a, rel, self.note(a, "one", "two"))
            write(self.b, rel, self.note(b, "three"))
            self.meet()
            self.assertEqual(read(self.b, rel).split("<!--")[0].rstrip("\n"), both.rstrip("\n"))
            self.assertEqual(read(self.b, rel).count("## Related"), 1)
            self.assertEqual(list(self.a.rglob("*.conflict-*")), [])

    def testABlockOnOneSideOnly(self):
        from links import auto  # noqa: PLC0415
        block = lambda *n: auto.withBlock("x\n", "related", "Related", [f"- [[{i}]]" for i in n])[2:]  # noqa: E731
        text = "# Git\n\none\n"
        for rel in ("knowledge/git.md", "diary/diary-2026-12-23.md"):
            links = text + "\n## Read later\n- [[knowledge/x]]\n- [[book]]\n"
            for ours, theirs in ((text + block("app"), links), (links, text + block("app"))):  # its first block; the other writes on
                got, other = merge.combine(rel, text.encode(), ours.encode(), theirs.encode())
                self.assertEqual((got.decode(), other), (links + block("app"), None))
            got, other = merge.combine(rel, (text + block("a")).encode(), text.encode(), (links + block("a", "b")).encode())
            self.assertEqual((got.decode(), other), (links + block("a", "b"), None))
            got, other = merge.combine(rel, (text + block("a")).encode(), text.encode(), (links + block("a")).encode())
            self.assertEqual((got.decode(), other), (links, None))  # it went on one side: it goes
        win = lambda x: x.replace("\n", "\r\n").encode()  # noqa: E731
        self.assertEqual(merge.combine("knowledge/git.md", win(text), win(text + block("app")), win(links)), (win(links + block("app")), None))

    def testTextOfOthersInABlockStays(self):
        self.share("projects/p/p.md", self.note("1\n2\n3\n", "one"))
        write(self.a, "projects/p/p.md", self.note("1\n2\n3\n", "two"))
        write(self.b, "projects/p/p.md", self.note("1\n2\n3\n", "one").replace("- [[one]]", "- [[one]]\nmy own line"))
        self.meet()
        self.assertTrue(any("my own line" in p.read_text() for p in (self.a / "projects").rglob("*.md")))


class TestByItem(unittest.TestCase):
    def check(self, base, ours, theirs, want):
        self.assertEqual(merge.byItem(base, ours, theirs), want)
        for x in (base, ours, theirs):
            self.assertEqual(merge.byItem(x, x, x), x)  # reading and writing changes nothing

    def testNotesOfOneItemFromBothSides(self):
        self.check(plan("- [ ] a", "  1"), plan("- [ ] a", "  1", "  pc"), plan("- [x] a", "  1", "  phone"),
                   plan("- [x] a", "  1", "  pc", "  phone"))

    def testUntickWins(self):
        self.check(plan("- [x] a"), plan("- [ ] a"), plan("- [x] a", "- [ ] b"), plan("- [ ] a", "- [ ] b"))

    def testOneSideMadeThePointABullet(self):
        """The rest of a ticked item moves to tomorrow under `- report`; the other machine moved `- [ ] report`."""
        one, two = "# d\n\n## Plan\n- report\n  - [ ] intro\n", "# d\n\n## Plan\n- [ ] report\n  - [ ] intro\n"
        for a, b in ((one, two), (two, one)):
            got = merge.combine("plans/plan-2026-12-24.md", None, a.encode(), b.encode())[0].decode()
            self.assertEqual(got.count("intro"), 1, got)

    def testSameTextTwice(self):
        self.check(plan("- [ ] a", "- [ ] a"), plan("- [x] a", "- [ ] a"), plan("- [ ] a", "- [ ] a", "- [ ] b"),
                   plan("- [x] a", "- [ ] a", "- [ ] b"))

    def testTemplateItemGoes(self):
        self.check(plan("- [ ]"), plan("- [ ] a"), plan("- [ ] b"), plan("- [ ] a", "- [ ] b"))
        self.check(plan("- [ ]"), plan("- [ ]", notes="x\n"), plan("- [ ]", notes="y\n"), plan("- [ ]", notes="x\ny\n"))

    def testNewSectionAndText(self):
        self.check(plan("- [ ] a"), plan("- [ ] a", notes="x\n\n## Mine\nm\n"), plan("- [ ] a", notes="y\n"),
                   plan("- [ ] a", notes="x\ny\n\n## Mine\nm\n"))

    def testSameTextUnderTwoItems(self):
        """`test` under ship A is not `test` under ship B."""
        a, b, c = (["- [ ] ship " + n, "  - [ ] test"] for n in "ABC")
        tick = ["- [ ] ship A", "  - [x] test"]
        self.check(plan(*a, *b), plan(*b), plan(*tick, *b), plan(*tick, *b))  # deleted there, ticked here: stays, with its item
        self.check(plan(*a, *b), plan(*c, *a, *b), plan(*tick, *b), plan(*c, *tick, *b))
        self.check(plan("- [ ] ship A", "- [ ] ship B"), plan(*a, "- [ ] ship B"), plan("- [ ] ship A", "- [ ] ship B", "  - [x] test"),
                   plan(*a, "- [ ] ship B", "  - [x] test"))

    def testBlocksStayWhole(self):
        one, two = "```\nls a\n\n# no heading\n```\n", "```\nls b\n```\n"
        self.check(plan("- [ ] a"), plan("- [ ] a", notes=one), plan("- [ ] a", notes=two), plan("- [ ] a", notes=one + two))
        one, two = "- topic A\n  - fixed bug\n", "- topic B\n  - fixed bug\n"
        self.check(plan("- [ ] a"), plan("- [ ] a", notes=one), plan("- [ ] a", notes=two), plan("- [ ] a", notes=one + two))
        one, two = "| a | b |\n|---|---|\n| 1 | 2 |\n", "text\n| c | d |\n|---|---|\n| 3 | 4 |\n"
        self.check(plan("- [ ] a"), plan("- [ ] a", notes=one), plan("- [ ] a", notes=two), plan("- [ ] a", notes=one + two))
        self.check(plan("- [ ] a"), plan("- [ ] a", notes="```\nnever closed\n"), plan("- [x] a"), plan("- [x] a", notes="```\nnever closed\n"))

    def testRandomEditsLoseNothingAndNeverComeBack(self):
        import random  # noqa: PLC0415
        rnd = random.Random(7)
        for _ in range(400):
            names = [f"i{n}" for n in range(rnd.randint(0, 6))]
            base = {n: rnd.random() < .3 for n in names}
            sides = []
            for side in "ab":
                now = {n: (not d if rnd.random() < .3 else d) for n, d in base.items() if rnd.random() > .25}
                now.update({f"{side}{n}": False for n in range(rnd.randint(0, 3))})
                sides.append(now)
            text = lambda items: plan(*(f"- [{'x' if d else ' '}] {n}" for n, d in items.items()))  # noqa: E731
            got = {m.group(4): m.group(2) == "x" for m in map(merge.ITEM.match, merge.byItem(text(base), *map(text, sides)).splitlines()) if m}
            want = {}
            for n in {*sides[0], *sides[1]}:
                one, two, was = sides[0].get(n), sides[1].get(n), base.get(n)
                if was is None or one is not None and two is not None:
                    want[n] = (one if two is None else two if one is None else two if one == was else one)
                elif (one if two is None else two) != was:  # deleted there, changed here
                    want[n] = one if two is None else two
            self.assertEqual(got, want, (base, sides))


class TestOldPowerCut(Two):
    """A brain of 0.24 or older was killed in the middle of its `git rebase`, then updated (sync/oldRebase.py)."""
    def halfDone(self) -> None:
        self.share("notes/x.md", "base\n")
        self.share("notes/y.md", "y\n")
        write(self.a, "notes/x.md", "from pc\n")
        sync.syncNow(self.a)
        write(self.b, "notes/x.md", "from server\n")
        sync.commitLocal(self.b, sync.config(self.b))
        sync.fetch(self.b, sync.config(self.b))
        (sync.home(self.b) / oldRebase.MARK).write_bytes(b"")
        subprocess.run(["git", "-C", str(self.b), "rebase", "-q", "--autostash", "origin/main"], capture_output=True)
        self.assertTrue((self.b / ".git/rebase-merge").is_dir())
        self.assertIn("<<<<<<<", read(self.b, "notes/x.md"))

    def testNotesWrittenAfterThePowerCutStay(self):
        self.halfDone()
        write(self.b, "notes/y.md", "IMPORTANT, written after the reboot\n")
        write(self.b, "notes/new.md", "new\n")
        self.meet()
        self.assertEqual(read(self.a, "notes/y.md"), "IMPORTANT, written after the reboot\n")
        self.assertEqual(read(self.a, "notes/new.md"), "new\n")
        self.assertEqual(read(self.a, "notes/x.md"), "from server\n")
        self.assertEqual([p.read_text() for p in (self.a / "notes").glob("x.conflict-*")], ["from pc\n"])
        self.assertFalse((sync.home(self.b) / oldRebase.LATE).exists())

    def testNoteWithMarksRewrittenAfterThePowerCut(self):
        self.halfDone()
        write(self.b, "notes/x.md", "I cleaned it up\n")
        self.meet()
        self.assertEqual(read(self.a, "notes/x.md"), "I cleaned it up\n")

    def testNoteWrittenBetweenTheMarksIsKeptAside(self):
        self.halfDone()
        write(self.b, "notes/x.md", read(self.b, "notes/x.md") + "one more line\n")
        self.meet()
        self.assertTrue(any("one more line" in p.read_text() for p in (self.a / "notes").glob("x.conflict-unfinished-*")))
        self.assertEqual(read(self.a, "notes/x.md"), "from server\n")

    def testNoteWrittenWhileTheTurnRuns(self):
        self.share("notes/x.md", "1\n2\n3\n")
        write(self.a, "notes/x.md", "pc\n2\n3\n")
        sync.syncNow(self.a)
        write(self.b, "notes/z.md", "z\n")
        real = sync.fetch
        with mock.patch.object(sync, "fetch", side_effect=lambda *a: (real(*a), write(self.b, "notes/x.md", "typed now\n2\n3\n"))):
            sync.syncNow(self.b)
        self.assertEqual(read(self.b, "notes/x.md"), "typed now\n2\n3\n")
        self.meet()


class TestSettingsAndWarnings(Two):
    def testBrokenSettingsComeBackFromTheCopy(self):
        for broken in (b"", b"\0\0\0\0", b"{\"enabled\": tr"):
            (sync.home(self.a) / "config.json").write_bytes(broken)
            self.assertTrue(sync.enabled(self.a))
            self.assertEqual(sync.config(self.a)["machine"], "pc")
        (sync.home(self.a) / "config.json").unlink()
        self.assertTrue(sync.enabled(self.a))

    def testBrokenSettingsWithoutACopyAreSaid(self):
        (sync.home(self.a) / "config.json").write_bytes(b"")
        (sync.home(self.a) / sync.CONFIG_BACKUP).write_bytes(b"")
        self.assertEqual([w["kind"] for w in sync.warnings(self.a)], ["config"])
        self.assertIn("broken", hooks.start(self.a)[0])
        self.assertIn("broken", sync.status(self.a)["warnings"][0]["text"])
        sync.turnOn(self.a)
        self.assertTrue(sync.enabled(self.a))

    def testThreeFailedTurnsWarnAndAGoodOneClears(self):
        git(self.a, "remote", "set-url", "origin", str(Path(self.tmp.name) / "gone.git"))
        kinds = []
        for _ in range(3):
            self.assertTrue(sync.tick(self.a).startswith("error"))
            kinds.append([w["kind"] for w in sync.warnings(self.a) if w["kind"] == "failing"])
        self.assertEqual(kinds, [[], [], ["failing"]])
        git(self.a, "remote", "set-url", "origin", str(self.remote))
        sync.tick(self.a)
        self.assertEqual([w for w in sync.warnings(self.a) if w["kind"] == "failing"], [])

    def testDriveBackupRunsThoughGitFails(self):
        git(self.a, "remote", "set-url", "origin", str(Path(self.tmp.name) / "gone.git"))
        with mock.patch.object(drive, "daily") as daily:
            self.assertTrue(sync.tick(self.a).startswith("error"))
        daily.assert_called_once()

    def testTooBigFileStaysHereAndSyncGoesOn(self):
        with mock.patch.object(sync, "MAX_FILE", 1000):
            write(self.a, "attachments/my video #1.bin", "x" * 2000)
            write(self.a, "notes/n.md", "n\n")
            self.meet(clean=False)
            self.assertTrue((self.b / "notes/n.md").is_file())
            self.assertFalse((self.b / "attachments").exists())
            self.assertEqual([w["path"] for w in sync.warnings(self.a) if w["kind"] == "big"], ["attachments/my video #1.bin"])
            write(self.a, "attachments/my video #1.bin", "small\n")
            write(self.a, "notes/n.md", "n2\n")
            self.meet()
            sync.tick(self.a), sync.tick(self.b)
            self.assertTrue((self.b / "attachments/my video #1.bin").is_file())
            self.assertEqual([w for w in sync.warnings(self.a) if w["kind"] == "big"], [])

    def testFileThatGrowsTooBigStaysHere(self):
        """It is in the repo already: the ignore list does not hold it back."""
        with mock.patch.object(sync, "MAX_FILE", 1000):
            self.share("notes/grow.md", "small\n")
            write(self.a, "notes/grow.md", "x" * 2000)
            for _ in range(3):
                write(self.a, "notes/n.md", f"{time.time()}\n")
                self.assertEqual(sync.tick(self.a), "pushed")
                self.assertEqual(git(self.remote, "show", "main:notes/grow.md").strip(), "small")
            self.assertEqual(len(read(self.a, "notes/grow.md")), 2000)
            self.assertEqual([w["path"] for w in sync.warnings(self.a) if w["kind"] == "big"], ["notes/grow.md"])
            write(self.a, "notes/grow.md", "small again\n")
            self.meet()
            self.assertEqual(read(self.b, "notes/grow.md"), "small again\n")

    def testRefusedPushSaysWhy(self):
        hook = self.remote / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\necho 'GH001: Large files detected'\nexit 1\n", newline="\n")
        hook.chmod(0o755)
        write(self.a, "notes/n.md", "n\n")
        self.assertIn("Large files", sync.tick(self.a))


if __name__ == "__main__":
    unittest.main()
