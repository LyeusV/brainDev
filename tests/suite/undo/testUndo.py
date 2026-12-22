"""undo/journal.py + `brain undo`: Claude journal through the real PreToolUse hook, preview, apply, conflicts,
git snapshot (Codex/Antigravity)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tests.helpers import DATA, RUNTIME, run

from undo import journal  # noqa: E402


def hook(brain: Path, data: dict) -> subprocess.CompletedProcess:
    script = brain / ".brain" / "hooks" / "preToolUse.py"
    env = {**os.environ, "LOCALAPPDATA": DATA.name}
    env.pop("BRAIN_SKIP", None)
    return subprocess.run([sys.executable, "-I", str(script)], input=json.dumps(data).encode("utf-8"),
                          capture_output=True, env=env)


class TestUndo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        run("init", str(self.brain))
        (self.brain / "knowledge" / "a.md").write_text("old A\n", encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(journal.root(self.brain), ignore_errors=True)
        self.tmp.cleanup()

    def write(self, sid, rel, text, tool="Write"):
        path = self.brain / rel
        r = hook(self.brain, {"session_id": sid, "tool_name": tool, "cwd": str(self.brain),
                              "tool_input": {"file_path": str(path), "content": text}})
        self.assertEqual(r.returncode, 0, r.stderr)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def testPreviewThenApply(self):
        self.write("sessAAAA1", "knowledge/a.md", "new A\n")
        self.write("sessAAAA1", "knowledge/a.md", "newer A\n")
        self.write("sessAAAA1", "projects/p/n.md", "made\n")
        r = run("undo", "--brain", str(self.brain))
        self.assertIn("~ knowledge/a.md  restore +1 -1", r.stdout)
        self.assertIn("- projects/p/n.md  trash", r.stdout)
        self.assertIn("preview only: 2 files", r.stdout)
        self.assertEqual((self.brain / "knowledge/a.md").read_text(encoding="utf-8"), "newer A\n")
        r = run("undo", "sessAAAA", "--apply", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.brain / "knowledge/a.md").read_text(encoding="utf-8"), "old A\n")
        self.assertFalse((self.brain / "projects/p/n.md").exists())
        trashed = [p.relative_to(self.brain / "trash").as_posix() for p in (self.brain / "trash").rglob("*.md")]
        self.assertTrue(any(t.endswith("knowledge/a.md") for t in trashed), trashed)
        self.assertTrue(any(t.endswith("projects/p/n.md") for t in trashed), trashed)
        self.assertIn("nothing to undo", run("undo", "sessAAAA", "--brain", str(self.brain)).stdout)

    def testLaterSessionIsConflict(self):
        self.write("sessAAAA1", "knowledge/a.md", "by A\n")
        self.write("sessBBBB1", "knowledge/a.md", "by B\n")
        r = run("undo", "sessAAAA", "--apply", "--brain", str(self.brain))
        self.assertIn("skipped knowledge/a.md", r.stdout)
        self.assertEqual((self.brain / "knowledge/a.md").read_text(encoding="utf-8"), "by B\n")
        run("undo", "sessAAAA", "--apply", "--force", "--brain", str(self.brain))
        self.assertEqual((self.brain / "knowledge/a.md").read_text(encoding="utf-8"), "old A\n")

    def testShellTargetAndSystemFoldersAndBlockedWrite(self):
        r = hook(self.brain, {"session_id": "sessCCCC1", "tool_name": "Bash", "cwd": str(self.brain),
                              "tool_input": {"command": "echo hi > knowledge/a.md && echo x > .brain/x.txt"}})
        self.assertEqual(r.returncode, 0)
        s = journal.find(self.brain, "sessCCCC")
        self.assertEqual(list(s["files"]), ["knowledge/a.md"])
        token = "ghp_" + "a1B2c3D4e5" * 4
        r = hook(self.brain, {"session_id": "sessDDDD1", "tool_name": "Write", "cwd": str(self.brain),
                              "tool_input": {"file_path": str(self.brain / "knowledge/b.md"), "content": token}})
        self.assertEqual(r.returncode, 2)
        self.assertIsNone(journal.find(self.brain, "sessDDDD"))

    def testBrainCommandsJournalThemselves(self):
        env = {"CLAUDE_CODE_SESSION_ID": "sessFFFF1234"}
        real = dict(os.environ)
        os.environ.update(env)
        try:
            from tasks import tasks
            rel = tasks.add(self.brain, "Journaled task")
        finally:
            os.environ.clear()
            os.environ.update(real)
        s = journal.find(self.brain, "sessFFFF")
        self.assertEqual(s["files"][rel]["state"], "new")

    @unittest.skipUnless(shutil.which("git"), "no git")
    def testSnapshot(self):
        subprocess.run(["git", "-C", str(self.brain), "init", "-q"], check=True)
        tree = journal.snapshot(self.brain, "codex", "sessEEEE")
        self.assertTrue(tree)
        (self.brain / "knowledge/a.md").write_text("codex A\n", encoding="utf-8")
        (self.brain / "knowledge/new.md").write_text("new\n", encoding="utf-8")
        status = subprocess.run(["git", "-C", str(self.brain), "status", "--porcelain"], capture_output=True, text=True)
        r = run("undo", "sessEEEE", "--apply", "--brain", str(self.brain))
        self.assertIn("restored knowledge/a.md", r.stdout)
        self.assertEqual((self.brain / "knowledge/a.md").read_text(encoding="utf-8"), "old A\n")
        self.assertFalse((self.brain / "knowledge/new.md").exists())
        log = subprocess.run(["git", "-C", str(self.brain), "log", "--oneline"], capture_output=True, text=True)
        self.assertEqual(log.stdout, "")  # no commit made
        self.assertTrue(status.stdout)

    def testParallelEditsKeepEveryFile(self):  # an agent edits several files in one step: one process each
        rels = [f"knowledge/n{i}.md" for i in range(8)]
        for rel in rels:
            (self.brain / rel).write_text(f"old {rel}\n", encoding="utf-8")
        with ThreadPoolExecutor(8) as pool:
            for r in pool.map(lambda rel: hook(self.brain, {
                    "session_id": "sessPPPP1", "tool_name": "Write", "cwd": str(self.brain),
                    "tool_input": {"file_path": str(self.brain / rel), "content": "x"}}), rels):
                self.assertEqual(r.returncode, 0, r.stderr)
        for rel in rels:
            (self.brain / rel).write_text("new\n", encoding="utf-8")
        s = journal.find(self.brain, "sessPPPP")
        self.assertEqual(sorted(s["files"]), rels)
        journal.apply(self.brain, s, journal.plan(self.brain, s))
        for rel in rels:
            self.assertEqual((self.brain / rel).read_text(encoding="utf-8"), f"old {rel}\n")

    def testUndoTwiceInOneMinuteKeepsBothCopies(self):
        self.write("sessTTTT1", "knowledge/a.md", "first try\n")
        s = journal.find(self.brain, "sessTTTT")
        journal.apply(self.brain, s, journal.plan(self.brain, s))
        (self.brain / "knowledge" / "a.md").write_text("second try\n", encoding="utf-8")
        journal.apply(self.brain, s, journal.plan(self.brain, s))
        kept = sorted(p.read_text(encoding="utf-8") for p in (self.brain / "trash").rglob("a.md"))
        self.assertEqual(kept, ["first try\n", "second try\n"])

    def testLaterEditOfAnOlderSessionIsAConflict(self):  # it began first, but wrote the file last
        self.write("sessOLD11", "knowledge/a.md", "one\n")
        self.write("sessNEW11", "knowledge/a.md", "two\n")
        self.write("sessOLD11", "knowledge/a.md", "three\n")
        s = journal.find(self.brain, "sessNEW1")
        self.assertIn("conflict", journal.plan(self.brain, s)[0])

    def testPrivateIsNotCopied(self):
        secret = self.brain / "private" / "keys.md"
        secret.write_text("zzSecret\n", encoding="utf-8")
        self.write("sessVVVV1", "private/keys.md", "changed\n")
        s = journal.find(self.brain, "sessVVVV")
        self.assertFalse(any(b"zzSecret" in p.read_bytes() for p in s["folder"].rglob("*") if p.is_file()))
        self.assertEqual(journal.plan(self.brain, s)[0]["action"], "skip")
        self.write("sessWWWW1", "private/new.md", "made\n")  # made by the session: nothing to copy, undo takes it away
        s = journal.find(self.brain, "sessWWWW")
        self.assertNotIn(journal.plan(self.brain, s)[0]["action"], ("skip", "conflict"))

    @unittest.skipUnless(shutil.which("git"), "no git")
    def testSnapshotTurkishName(self):
        git = lambda *a: subprocess.run(["git", "-C", str(self.brain), *a], capture_output=True, check=True)  # noqa: E731
        name = self.brain / "notes" / "ders \u015f\u0131\u011f.md"
        name.parent.mkdir(exist_ok=True)
        name.write_text("old\n", encoding="utf-8")
        git("init", "-q")
        journal.snapshot(self.brain, "codex", "turk1111")
        name.write_text("new\n", encoding="utf-8")
        s = journal.find(self.brain, "turk1111")
        self.assertEqual([i["rel"] for i in journal.plan(self.brain, s)], ["notes/ders \u015f\u0131\u011f.md"])
        journal.apply(self.brain, s, journal.plan(self.brain, s))
        self.assertEqual(name.read_text(encoding="utf-8"), "old\n")

    @unittest.skipUnless(shutil.which("git"), "no git")
    def testSnapshotLeavesPrivateAloneAndShowsDiff(self):
        subprocess.run(["git", "-C", str(self.brain), "init", "-q"], check=True)
        mine = self.brain / "private" / "mine.md"
        mine.write_text("old\n", encoding="utf-8")
        journal.snapshot(self.brain, "codex", "privAAAA")
        mine.write_text("the user's edit\n", encoding="utf-8")
        (self.brain / "private" / "new.md").write_text("x\n", encoding="utf-8")
        (self.brain / "knowledge/a.md").write_text("codex A\n", encoding="utf-8")
        r = run("undo", "privAAAA", "--diff", "--brain", str(self.brain))
        self.assertNotIn("private", r.stdout)
        self.assertIn("-codex A", r.stdout)
        self.assertIn("+old A", r.stdout)
        run("undo", "privAAAA", "--apply", "--brain", str(self.brain))
        self.assertEqual(mine.read_text(encoding="utf-8"), "the user's edit\n")
        self.assertTrue((self.brain / "private" / "new.md").is_file())


if __name__ == "__main__":
    unittest.main()
