"""links/auto.py: Related and Contents blocks, only our block changes, orphans, session pass, removal."""

import os
import stat
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from tests import ready
from tests.helpers import run

from core import sections  # noqa: E402
from links import auto  # noqa: E402
from memory import cardReminder  # noqa: E402
from search import index  # noqa: E402

TOPICS = {
    "pg": "PgBouncer pooling Postgres replication vacuum indexes WAL checkpoint",
    "garden": "tomato seedlings compost mulch watering trellis pruning blight",
    "guitar": "guitar chords fingerpicking capo tuning fretboard arpeggio strumming",
}


def write(brain: Path, rel: str, text: str) -> Path:
    path = brain / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))
    return path


def body(topic: str, i: int) -> str:
    words = TOPICS[topic].split()
    picked = " ".join(words[(i + k) % len(words)] for k in range(6))
    return f"# {topic.title()} note {i}\n\nAbout {picked}. More on {words[i % len(words)]} and {words[(i + 3) % len(words)]}.\n"


@unittest.skipUnless(index.available(), "no FTS5 in this SQLite")
class TestAuto(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        ready.brain(self.brain)
        for topic, folder in (("pg", "knowledge"), ("garden", "areas/garden"), ("guitar", "resources")):
            for i in range(4):
                write(self.brain, f"{folder}/{topic}{i}.md", body(topic, i))
        write(self.brain, "projects/shop/shop.md", "# Shop\n\nShop uses PgBouncer pooling with Postgres replication "
              "and a vacuum plan.\n")
        write(self.brain, "projects/shop/deploy.md", "# Deploy\n\nSteps.\n")
        write(self.brain, "private/pgSecret.md", "# PgBouncer Postgres pooling replication vacuum secret\n")

    def tearDown(self):
        self.tmp.cleanup()

    def text(self, rel):
        return (self.brain / rel).read_text(encoding="utf-8")

    def testRelatedStaysOnTopic(self):
        auto.run(self.brain)
        shop = self.text("projects/shop/shop.md")
        self.assertIn("## Related", shop)
        block = shop[shop.index(auto.BLOCKS["related"][0]):]
        self.assertIn("[[pg", block)
        self.assertNotIn("garden", block)
        self.assertNotIn("guitar", block)
        self.assertNotIn("pgSecret", block)
        self.assertTrue(shop.startswith("# Shop\n\nShop uses PgBouncer"))
        g = self.text("resources/guitar1.md")
        self.assertIn("[[guitar", g)
        self.assertNotIn("[[pg", g)

    def testShortTasksAreNotRelatedByTheirTemplate(self):
        for title in ("Buy a new bicycle", "Pasaport yenile", "Renew car insurance", "Call the bank", "Fix the lamp"):
            r = run("task", "add", title, "--brain", str(self.brain))
            self.assertEqual(r.returncode, 0, r.stderr)
        auto.run(self.brain)
        for f in (self.brain / "tasks").glob("*.md"):
            self.assertNotIn("## Related", f.read_text(encoding="utf-8"), f.name)

    def testIdempotentAndOnlyOurBlock(self):
        auto.run(self.brain)
        before = self.text("projects/shop/shop.md")
        self.assertEqual([line for line in auto.run(self.brain) if "related" in line], [])
        edited = before.replace("a vacuum plan.", "a vacuum plan. Edited by hand.")
        write(self.brain, "projects/shop/shop.md", edited)
        auto.run(self.brain)
        after = self.text("projects/shop/shop.md")
        self.assertIn("Edited by hand.", after)
        self.assertEqual(after.count(auto.BLOCKS["related"][0]), 1)

    def testAlreadyLinkedNotRepeated(self):
        write(self.brain, "projects/shop/shop.md", self.text("projects/shop/shop.md") + "See [[pg0]].\n")
        auto.run(self.brain)
        block = self.text("projects/shop/shop.md").split(auto.BLOCKS["related"][0])[1]
        self.assertNotIn("[[pg0]]", block)

    def testContents(self):
        auto.run(self.brain)
        shop = self.text("projects/shop/shop.md")
        self.assertIn("## Contents", shop)
        self.assertIn("- [[deploy]]", shop)
        out = auto.moc(self.brain, "resources")
        self.assertTrue(out and out[0].startswith("contents: resources/resources.md"))
        self.assertIn("- [[guitar0]]", self.text("resources/resources.md"))
        self.assertEqual(auto.moc(self.brain, "private"), ["moc: private: not a note folder"])

    def testChangedMeanwhileIsSkipped(self):
        path = self.brain / "projects/shop/shop.md"
        text = path.read_text(encoding="utf-8")
        self.assertFalse(auto.write(self.brain, "projects/shop/shop.md", text, text + "x", path.stat().st_mtime_ns - 1))

    def testOrphansAndRemove(self):
        orphans = auto.orphans(self.brain)
        self.assertIn("resources/guitar0.md", orphans)
        auto.run(self.brain)
        self.assertNotIn("resources/guitar0.md", auto.orphans(self.brain))
        changed = auto.remove(self.brain)
        self.assertIn("projects/shop/shop.md", changed)
        self.assertNotIn("brain:", self.text("projects/shop/shop.md"))
        self.assertTrue(self.text("projects/shop/shop.md").endswith("vacuum plan.\n"))

    def testAfterSessionOnlyChanged(self):
        auto.afterSession(self.brain)  # first: everything
        path = write(self.brain, "resources/guitar9.md", body("guitar", 2))
        os.utime(path, (time.time() + 5, time.time() + 5))
        report = auto.afterSession(self.brain)
        self.assertTrue(report)
        self.assertIn("related: resources/guitar9.md (4 links)", report)
        self.assertTrue(all("guitar" in line for line in report), report)  # it and its neighbours, nothing else
        self.assertIn("[[guitar9]]", self.text("resources/guitar0.md"))

    def testGoneNotesAndConflictCopiesAreNotNamed(self):
        copy = "resources/guitar1.conflict-pc-2027-03-01.md"
        write(self.brain, copy, body("guitar", 1))
        write(self.brain, "projects/shop/deploy.conflict-pc-2027-03-01-2.md", "# Deploy\n\nSteps.\n")
        auto.afterSession(self.brain)
        self.assertNotIn("## Related", self.text(copy))
        named = lambda word: [p.name for p in self.brain.rglob("*.md") if f"[[{word}" in p.read_text(encoding="utf-8")]  # noqa: E731
        self.assertEqual((named("guitar1.conflict"), named("deploy.conflict")), ([], []))
        self.assertTrue(named("guitar1]]"))
        self.assertNotIn(copy, auto.orphans(self.brain))
        (self.brain / "resources/guitar1.md").unlink()
        auto.afterSession(self.brain)
        self.assertEqual(named("guitar1]]"), [])
        self.assertTrue(named("guitar1.conflict"))  # the copy was kept: it is the note now
        self.assertIn("## Related", self.text(copy))
        self.assertTrue(named("guitar2]]"))
        with mock.patch.object(auto, "read", side_effect=AssertionError):  # nothing came or went: no note is opened
            self.assertEqual(auto.deadLinks(self.brain), [])

    def testOneBadNoteStopsNothing(self):
        """Not UTF-8, read-only, held open by a program: the other notes get their links, these stay as they are."""
        old = "# Eski PgBouncer pooling Postgres replication vacuum \u015feftali\n".encode("cp1254")
        (self.brain / "knowledge" / "old.md").write_bytes(old)
        (self.brain / "projects/legacy").mkdir()
        (self.brain / "projects/legacy/legacy.md").write_bytes(old)  # a hub too
        write(self.brain, "projects/legacy/other.md", "# Other\n\nx\n")
        locked = self.brain / "knowledge" / "pg0.md"
        os.chmod(locked, stat.S_IREAD)
        real = auto.fsUtil.atomicWrite

        def inUse(path, *a, **k):
            if Path(path).name == "pg1.md":
                raise PermissionError("open in another program")
            return real(path, *a, **k)
        with mock.patch.object(auto.fsUtil, "atomicWrite", inUse):
            report = auto.afterSession(self.brain)
        self.assertIn("## Related", self.text("projects/shop/shop.md"))
        self.assertIn("## Contents", self.text("projects/shop/shop.md"))
        self.assertIn("## Related", self.text("knowledge/pg2.md"))
        self.assertEqual((self.brain / "knowledge" / "old.md").read_bytes(), old)
        self.assertNotIn("## Related", self.text("knowledge/pg1.md"))
        self.assertTrue(any(x.startswith("related: knowledge/pg1.md") and "skipped" in x for x in report), report)
        self.assertGreater(auto.readState(self.brain)["lastPass"], 0)
        auto.orphans(self.brain)
        self.assertIn("projects/shop/shop.md", auto.remove(self.brain))

    def testOwnWritesAreNotLookedAtAgain(self):
        """The pass's own blocks: no work for the next pass, no work of a session (card reminder)."""
        begin = time.time()
        time.sleep(0.05)  # Windows: time.time() is up to 16 ms behind the time of a file written just now
        auto.afterSession(self.brain)
        state = auto.readState(self.brain)
        self.assertTrue(auto.changedNotes(self.brain, state["lastPass"]))
        self.assertEqual(auto.changedNotes(self.brain, state["lastPass"], state["wrote"]), [])
        self.assertFalse(cardReminder.brainChangedSince(self.brain.resolve() / "resources", begin - cardReminder.START_SLACK))
        path = write(self.brain, "resources/guitar1.md", self.text("resources/guitar1.md") + "\nmine\n")
        os.utime(path, (time.time() + 5, time.time() + 5))
        self.assertEqual(auto.changedNotes(self.brain, state["lastPass"], state["wrote"]), ["resources/guitar1.md"])
        self.assertTrue(cardReminder.brainChangedSince(self.brain.resolve() / "resources", begin))

    def testNewlinesAndMarkOfTheNoteStay(self):
        path = self.brain / "projects/shop/shop.md"
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes().replace(b"\n", b"\r\n"))
        auto.run(self.brain)
        raw = path.read_bytes()
        self.assertIn(b"## Related", raw)
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf# Shop\r\n"))
        self.assertEqual(raw.count(b"\n"), raw.count(b"\r\n"))
        self.assertEqual([line for line in auto.run(self.brain) if "related" in line], [])

    def testEditJustBeforeTheWriteWins(self):
        """A note saved while its new text is on the way to the disk: the last look is right before the replace."""
        path = self.brain / "projects/shop/shop.md"
        real = auto.fsUtil.holds

        def saved(target, text):
            if Path(target).name == "shop.md":
                write(self.brain, "projects/shop/shop.md", "# Shop\n\nmy new line\n")
            return real(target, text)
        with mock.patch.object(auto.fsUtil, "holds", saved):
            auto.run(self.brain, contents=False)
        self.assertEqual(path.read_text(encoding="utf-8"), "# Shop\n\nmy new line\n")

    def testLinksAreFoundWithoutTheLock(self):
        """Only the writing is inside hold (the sync lock): finding the links takes seconds in a big brain."""
        events = []

        @contextmanager
        def hold():
            events.append("locked")
            yield
            events.append("free")
        with mock.patch.object(auto, "edits", side_effect=lambda *a: events.append("find") or []):
            auto.afterSession(self.brain, hold)
        self.assertEqual(events, ["find", "locked", "free"])

    def testDoctorReportsOrphansAndDuplicates(self):
        para = "This long paragraph about PgBouncer pooling was pasted into two notes word for word, on purpose here."
        write(self.brain, "knowledge/dupA.md", f"# A\n\n{para}\n\nOther text A.\n")
        write(self.brain, "knowledge/dupB.md", f"# B\n\n{para}\n")
        import json
        r = run("doctor", "--json", "--brain", str(self.brain))
        items = [i["message"] for i in json.loads(r.stdout)["items"] if i["check"] == "graph"]
        self.assertTrue(any("notes without any link: areas/garden/garden0.md" in m for m in items), items)
        self.assertTrue(any("knowledge/dupA.md ~ knowledge/dupB.md" in m for m in items), items)

    def testCli(self):
        r = run("related", "--all", "--preview", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("related: projects/shop/shop.md", r.stdout)
        self.assertNotIn("brain:related", self.text("projects/shop/shop.md"))
        r = run("moc", "projects/shop", "--brain", str(self.brain))
        self.assertIn("contents: projects/shop/shop.md", r.stdout)

    def testStartMarkWithoutEndIsUserText(self):
        start, end = auto.BLOCKS["related"]
        for text in (f"# A\n\n{start}\n## Related\n- [[x]]\n\nmine, written below\n",
                     f"# A\n\nThe mark is `{start}` here.\n\nmine\n\n{start}\n- [[x]]\n{end}\n",
                     f"# A\n\nmine\n{end}\nmore of mine\n"):
            for lines in ([], ["- [[new]]"]):
                new = auto.withBlock(text, "related", "Related", lines)
                new = auto.withBlock(new, "related", "Related", lines)  # the next pass
                self.assertIn("mine", new)
                self.assertIn("# A", new)

    def testNoteChangedDuringThePassIsSeenNext(self):
        auto.afterSession(self.brain)
        real = auto.run

        def slow(brain, notes, **how):
            report = real(brain, notes, **how)
            write(self.brain, "knowledge/late.md", body("pg", 9))
            time.sleep(0.05)
            return report
        auto.run = slow
        try:
            write(self.brain, "knowledge/pg1.md", body("pg", 1) + "\nmore\n")
            auto.afterSession(self.brain)
        finally:
            auto.run = real
        self.assertIn("knowledge/late.md", auto.changedNotes(self.brain, auto.readState(self.brain)["lastPass"]))

    def testNoSuchNote(self):
        before = self.text("projects/shop/shop.md")
        r = run("related", "nope.md", "--brain", str(self.brain))
        self.assertEqual((r.returncode, r.stderr.strip()), (1, "error: no note nope.md"))
        self.assertEqual(self.text("projects/shop/shop.md"), before)

    def testSessionsThatEndTogetherShareOnePass(self):
        calls = []

        def during(brain, hold):
            calls.append(1)
            if len(calls) == 1:
                self.assertEqual([auto.afterSession(brain), auto.afterSession(brain)], [[], []])
            return ["x"]
        with mock.patch.object(auto, "onePass", during):
            self.assertEqual(auto.afterSession(self.brain), ["x", "x"])

    def testNamesWithBrackets(self):
        write(self.brain, "projects/shop/[draft] offer.md", body("pg", 1))
        shop = self.text("projects/shop/shop.md")
        for _ in range(3):
            auto.run(self.brain)
        self.assertNotIn("draft", self.text("projects/shop/shop.md") + self.text("knowledge/pg1.md"))
        self.assertNotIn("draft", sections.foreign("\n".join(["<", *sections.BLOCKS["related"]]), "related"))
        old = "\n".join([sections.BLOCKS["related"][0], "## Related", "- [[[draft] offer]]", "- [[a]] and [[b]]", sections.BLOCKS["related"][1]])
        self.assertEqual(sections.foreign(old, "related"), "- [[a]] and [[b]]")  # what 0.26.1 wrote is ours, a sentence is not
        auto.remove(self.brain)
        self.assertEqual(self.text("projects/shop/shop.md"), shop)

    def testBlockQuotedInCodeIsAnExample(self):
        start, end = sections.BLOCKS["related"]
        quoted = f"# How it looks\n\nPgBouncer pooling Postgres replication vacuum.\n\n```\n{start}\n## Related\n- [[mine]]\n{end}\n```\n"
        write(self.brain, "knowledge/how.md", quoted)
        for _ in range(2):
            auto.run(self.brain)
        text = self.text("knowledge/how.md")
        self.assertTrue(text.startswith(quoted), text)
        self.assertEqual(text.count(start), 2)
        auto.remove(self.brain)
        self.assertEqual(self.text("knowledge/how.md"), quoted)

    def testRemovePreviewWritesNothing(self):
        auto.run(self.brain)
        before = self.text("knowledge/pg1.md")
        r = run("related", "--remove", "--preview", "--brain", str(self.brain))
        self.assertIn("would remove", r.stdout)
        self.assertEqual(self.text("knowledge/pg1.md"), before)

    def testMocInAnotherCase(self):
        run("moc", "projects/shop", "--brain", str(self.brain))
        before = self.text("projects/shop/shop.md")
        self.assertIn("- [[deploy]]", before)
        self.assertEqual(run("moc", "Projects/Shop", "--brain", str(self.brain)).returncode, 0)
        self.assertEqual(self.text("projects/shop/shop.md"), before)
        self.assertIn("shop.md", os.listdir(self.brain / "projects/shop"))
        self.assertEqual(run("moc", "projects/none", "--brain", str(self.brain)).returncode, 1)


if __name__ == "__main__":
    unittest.main()
