"""undo/store.py, undo/journal.py + `brain undo`: whole turns through the real hooks of each client (moves, deletions,
scripts, brain's own commands), exact writes, parallel sessions, conflicts, what is never copied, the undo file itself."""

import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock

from tests.helpers import DATA, RUNTIME, run  # noqa: F401

from core import paths  # noqa: E402
from sync import sync  # noqa: E402
from tests.suite.sync.testSync import SyncCase, read, write  # noqa: E402
from undo import cli, journal, store  # noqa: E402
from web.store import Store as WebStore  # noqa: E402

HOOKS = {"start": "sessionStart", "prompt": "userPrompt", "tool": "preToolUse", "stop": "stop"}


class Brain(unittest.TestCase):
    """One brain folder per class (copying the runtime takes time), emptied for every test."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.brain = Path(cls.tmp.name).resolve() / "brain"
        shutil.copytree(RUNTIME, cls.brain / ".brain", ignore=shutil.ignore_patterns("__pycache__", "static"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        for folder in ("knowledge", "projects", "private", "memory", "trash"):
            (self.brain / folder).mkdir()
        (self.brain / "AGENTS.md").write_text("x\n", encoding="utf-8")
        self.put("knowledge/a.md", "old A\n")

    def tearDown(self):
        shutil.rmtree(store.root(self.brain), ignore_errors=True)
        shutil.rmtree(DATA.name + "/brain/sessions", ignore_errors=True)
        for p in self.brain.iterdir():
            if p.is_dir() and p.name != ".brain":
                shutil.rmtree(p)
            elif p.is_file():
                p.unlink()

    def put(self, rel, text):
        path = self.brain / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8") if isinstance(text, str) else text)

    def text(self, rel):
        return (self.brain / rel).read_bytes().decode("utf-8")

    def files(self):
        """Every note with its content (not trash/ and the runtime)."""
        return {p.relative_to(self.brain).as_posix(): p.read_bytes() for p in self.brain.rglob("*")
                if p.is_file() and p.relative_to(self.brain).parts[0] not in (".brain", "trash", ".git")}

    def hook(self, event, sid, agent="claude", env=None, **data):
        script = self.brain / ".brain" / "hooks" / (HOOKS[event] + ".py")
        key = "conversationId" if agent == "antigravity" else "session_id"
        r = subprocess.run([sys.executable, "-I", str(script), *(["--agent", agent] if agent != "claude" else [])],
                           input=json.dumps({key: sid, "cwd": str(self.brain), **data}).encode("utf-8"),
                           capture_output=True, env={**os.environ, "BRAIN_HOOK_RAISE": "1", **(env or {})})
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def turn(self, sid, work, agent="claude"):
        """One whole turn: message, a shell command that does `work`, stop."""
        self.hook("prompt", sid, agent, prompt="do it")
        if agent == "claude":
            self.hook("tool", sid, tool_name="Bash", tool_input={"command": "python work.py"})
        work()
        self.hook("stop", sid, agent)

    def write(self, sid, rel, text, tool="Write"):
        """Claude's Write tool: announced by the hook, then written."""
        self.hook("tool", sid, tool_name=tool, tool_input={"file_path": str(self.brain / rel), "content": text})
        self.put(rel, text)

    def undo(self, *args):
        env = os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
        try:
            return run("undo", *args, "--brain", str(self.brain))
        finally:
            if env is not None:
                os.environ["CLAUDE_CODE_SESSION_ID"] = env

    def plan(self, sid):
        s = journal.find(self.brain, sid)
        return s, {i["rel"]: i for i in journal.plan(self.brain, s)}


class TestTurns(Brain):
    def testMoveDeleteScriptAndBrainTrashComeBack(self):
        self.put("knowledge/b.md", "B\n")
        self.put("knowledge/c.md", "C\r\nwith CRLF\r\n")
        self.put("projects/p/d.md", "D\n")
        for agent in ("claude", "codex", "antigravity"):
            with self.subTest(agent=agent):
                before = self.files()
                sid = f"{agent[:4]}1234"
                self.hook("start", sid, agent)

                def work():
                    os.rename(self.brain / "knowledge/a.md", self.brain / "projects/moved.md")
                    (self.brain / "knowledge/b.md").unlink()
                    self.put("knowledge/c.md", "sed was here\n")
                    self.put("projects/new/deep/n.md", "made\n")
                    self.assertEqual(run("trash", str(self.brain / "projects/p/d.md"), "--brain", str(self.brain)).returncode, 0)
                if agent == "antigravity":  # it has no message event
                    work()
                    self.hook("stop", sid, agent)
                else:
                    self.turn(sid, work, agent)
                out = self.undo(sid).stdout
                self.assertIn("move back   projects/moved.md -> knowledge/a.md", out)
                self.assertIn("bring back  knowledge/b.md  (it was deleted)", out)
                self.assertIn("put back    knowledge/c.md  (changed +1 -2 lines)", out)
                self.assertIn("to trash/   projects/new/deep/n.md  (new)", out)
                self.assertIn("bring back  projects/p/d.md", out)
                self.assertIn("preview only: 5 files.", out)
                self.assertIn("note: what you changed by hand", out)  # it cannot be told apart
                self.assertEqual(self.undo(sid, "--apply").returncode, 0)
                self.assertEqual(self.files(), before)
                self.assertFalse((self.brain / "projects/new").exists())
                kept = [p.read_text(encoding="utf-8") for p in (self.brain / "trash").rglob("*.md")]
                self.assertIn("sed was here\n", kept)
                self.assertIn("made\n", kept)
                self.assertIn("nothing to undo", self.undo(sid).stdout)

    def testAnUndoCanBeUndone(self):
        def work():
            os.rename(self.brain / "knowledge/a.md", self.brain / "knowledge/z.md")
            self.put("knowledge/n.md", "made\n")
        self.turn("sessUUUU", work)
        after = self.files()
        out = self.undo("sessUUUU", "--apply").stdout
        back = out.split("brain undo ")[-1].split()[0]
        self.assertNotEqual(self.files(), after)
        self.assertIn("the undo of", self.undo("--list").stdout)
        self.assertIn("sessUUUU", self.undo().stdout)  # without a name never the undo itself
        self.undo(back, "--apply")
        self.assertEqual(self.files(), after)

    def testWhatOthersWriteLaterIsNoPartOfTheSession(self):
        self.put("knowledge/b.md", "old B\n")
        self.hook("start", "codexAAA", "codex")
        self.turn("codexAAA", lambda: self.put("knowledge/a.md", "codex\n"), "codex")
        self.put("knowledge/user.md", "the user's own\n")  # after the answer
        self.put("knowledge/b.md", "the user's B\n")
        self.turn("claudeBB", lambda: self.put("knowledge/claude.md", "x\n"))
        out = self.undo("codexAAA", "--apply").stdout
        self.assertIn("restored knowledge/a.md", out)
        self.assertEqual([self.text(f"knowledge/{n}.md") for n in ("a", "b", "user", "claude")],
                         ["old A\n", "the user's B\n", "the user's own\n", "x\n"])

    def testManyFilesAreNotAllListed(self):
        for i in range(70):
            self.put(f"projects/n{i}.md", "x\n")
        self.turn("sessMANY", lambda: shutil.rmtree(self.brain / "projects"))
        self.assertIn("... and 10 more files", self.undo("sessMANY").stdout)
        out = self.undo("sessMANY", "--apply").stdout
        self.assertIn("... and 10 more files undone", out)
        self.assertIn("to take this undo back", out)
        self.assertEqual(len(list((self.brain / "projects").iterdir())), 70)

    def testChangedLaterIsSkippedUnlessForced(self):
        self.turn("sessAAAA", lambda: (self.put("knowledge/a.md", "by A\n"), self.put("knowledge/n.md", "new\n")))
        self.put("knowledge/a.md", "the user went on\n")
        out = self.undo("sessAAAA").stdout
        self.assertIn("not without --force: changed later by you or another program", out)
        self.assertIn("preview only: 1 files; 1 more with --force", out)
        out = self.undo("sessAAAA", "--apply").stdout
        self.assertIn("skipped knowledge/a.md: changed later", out)
        self.assertEqual(self.text("knowledge/a.md"), "the user went on\n")
        self.assertFalse((self.brain / "knowledge/n.md").exists())
        self.undo("sessAAAA", "--apply", "--force")
        self.assertEqual(self.text("knowledge/a.md"), "old A\n")
        self.assertIn("the user went on\n", [p.read_text(encoding="utf-8") for p in (self.brain / "trash").rglob("a.md")])

    def testMovedAndChangedByOthersStaysWhole(self):
        self.turn("sessMMMM", lambda: os.rename(self.brain / "knowledge/a.md", self.brain / "knowledge/m.md"))
        self.put("knowledge/m.md", "the user went on here\n")
        self.undo("sessMMMM", "--apply")
        self.assertEqual(self.text("knowledge/m.md"), "the user went on here\n")
        self.assertFalse((self.brain / "knowledge/a.md").exists())  # no second note of the same thing

    def testMovedAndChangedInOneSession(self):
        self.hook("prompt", "sessEEEE", prompt="x")
        self.hook("tool", "sessEEEE", tool_name="Bash", tool_input={"command": "mv"})
        os.rename(self.brain / "knowledge/a.md", self.brain / "knowledge/e.md")
        self.write("sessEEEE", "knowledge/e.md", "changed too\n", "Edit")
        self.hook("stop", "sessEEEE")
        self.assertIn("moved from knowledge/a.md and changed", self.undo("sessEEEE").stdout)
        self.undo("sessEEEE", "--apply")
        self.assertEqual(self.text("knowledge/a.md"), "old A\n")
        self.assertFalse((self.brain / "knowledge/e.md").exists())

    def testFolderInTheFilesPlace(self):
        self.put("knowledge/b.md", "B\n")
        before = self.files()

        def work():
            for n in ("a", "b"):
                (self.brain / f"knowledge/{n}.md").rename(self.brain / f"projects/{n}2.md")
                self.put(f"knowledge/{n}.md/deep/x.md", "x\n")
            self.put("projects/b2.md", "changed\n")  # moved and changed: comes back from the record, not by a move
            (self.brain / "knowledge/a.md/deep/x.md").unlink()  # an empty folder is left
        self.turn("sessFOLD", work)
        self.undo("sessFOLD", "--apply")
        self.assertEqual(self.files(), before)

    def testCaseOnlyRename(self):
        self.turn("sessCASE", lambda: os.rename(self.brain / "knowledge/a.md", self.brain / "knowledge/A.md"))
        self.undo("sessCASE", "--apply")
        self.assertIn("a.md", os.listdir(self.brain / "knowledge"))
        self.assertNotIn("A.md", os.listdir(self.brain / "knowledge"))
        self.assertIn("nothing to undo", self.undo("sessCASE").stdout)

    @unittest.skipUnless(os.name == "nt", "names that differ only in case are two files elsewhere")
    def testAnothersFileOfTheSameNameInOtherCase(self):
        self.turn("sessLOWR", lambda: (self.brain / "knowledge/a.md").unlink())
        self.turn("codexUPR", lambda: self.put("knowledge/A.MD", "codex\n"), "codex")
        self.assertIn("skipped knowledge/a.md: there is a new file at its place", self.undo("sessLOWR", "--apply").stdout)
        self.assertEqual(self.text("knowledge/A.MD"), "codex\n")

    @unittest.skipUnless(os.name == "nt", "names that differ only in case are two files elsewhere")
    def testMoveWaitsForTheMoveThatFreesItsPlace(self):
        self.put("knowledge/m.md", "M\n")

        def work():
            os.rename(self.brain / "knowledge/m.md", self.brain / "projects/x.md")
            os.rename(self.brain / "knowledge/a.md", self.brain / "knowledge/M.MD")
        self.turn("sessWAIT", work)
        after = self.files()
        back = self.undo("sessWAIT", "--apply").stdout.split("brain undo ")[-1].split()[0]
        self.assertEqual({r: self.text(r) for r in ("knowledge/a.md", "knowledge/m.md")},
                         {"knowledge/a.md": "old A\n", "knowledge/m.md": "M\n"})
        self.undo(back, "--apply")  # a.md goes to M.MD, where m.md still is
        self.assertEqual(self.files(), after)

    def testTurnGoesOnWhileAStopHookSendsTheAgentBack(self):
        self.hook("start", "codexGGG", "codex")
        self.hook("prompt", "codexGGG", "codex", prompt="x")
        self.put("knowledge/a.md", "one\n")
        os.utime(self.brain / "knowledge/a.md", (time.time() + 10,) * 2)  # later than the start by more than START_SLACK
        self.assertIn(b'"block"', self.hook("stop", "codexGGG", "codex").stdout)  # the card reminder
        self.put("knowledge/card.md", "card\n")
        self.hook("stop", "codexGGG", "codex", stop_hook_active=True)
        self.assertEqual(sorted(self.plan("codexGGG")[1]), ["knowledge/a.md", "knowledge/card.md"])

    def testTurnWithoutAStop(self):  # the user stops the answer, or the window is closed
        self.hook("prompt", "sessCUT1", prompt="x")
        self.hook("tool", "sessCUT1", tool_name="Bash", tool_input={"command": "x"})
        self.put("knowledge/a.md", "cut\n")
        from sync import hooks  # noqa: PLC0415
        stdin = mock.Mock(buffer=io.BytesIO(json.dumps({"session_id": "sessCUT1", "cwd": str(self.brain)}).encode()))
        with mock.patch.object(hooks, "end"), mock.patch.object(paths, "ROOT", self.brain), mock.patch.object(sys, "stdin", stdin):
            hooks.endMain()  # SessionEnd (its other work runs in the background)
        self.put("knowledge/later.md", "the user's\n")
        self.assertEqual(list(self.plan("sessCUT1")[1]), ["knowledge/a.md"])
        self.hook("prompt", "sessCUT2", prompt="x")  # closed without any event: over when idle
        with store.Store(self.brain) as st:
            st.con.execute("UPDATE session SET seen=seen-? WHERE session='sessCUT2'", (journal.IDLE_MAX + 60,))
        self.put("knowledge/idle.md", "the user's\n")
        self.assertIsNone(next((s for s in journal.sessions(self.brain) if "knowledge/idle.md" in s["files"]), None))

    def testAntigravityLaterTurns(self):
        self.hook("start", "agy11111", "antigravity")
        self.put("knowledge/one.md", "1\n")
        self.hook("stop", "agy11111", "antigravity")
        self.put("knowledge/two.md", "2\n")
        self.turn("claudeCC", lambda: self.put("knowledge/claude.md", "x\n"))  # looks at the brain in between
        self.hook("stop", "agy11111", "antigravity")
        self.assertEqual(sorted(self.plan("agy11111")[1]), ["knowledge/one.md", "knowledge/two.md"])

    def testLinkedProjectShell(self):  # no PreToolUse for the shell there
        with tempfile.TemporaryDirectory() as project:
            self.hook("prompt", "sessLINK", cwd=project, prompt="x")
            self.put("knowledge/a.md", "from the project\n")
            self.hook("stop", "sessLINK", cwd=project)
        self.assertEqual(self.plan("sessLINK")[1]["knowledge/a.md"]["action"], "restore")


class TestWhoWroteIt(Brain):
    def testExactWritesOfParallelSessions(self):
        for sid in ("sessAAAA", "sessBBBB"):
            self.hook("prompt", sid, prompt="x")
        self.write("sessAAAA", "knowledge/a.md", "by A\n")
        self.write("sessBBBB", "knowledge/b.md", "by B\n")
        for sid in ("sessAAAA", "sessBBBB"):
            self.hook("stop", sid)
        self.assertNotIn("note:", self.undo("sessAAAA").stdout)
        self.assertEqual([(sorted(p), [i.get("conflict") for i in p.values()]) for p in
                          (self.plan("sessAAAA")[1], self.plan("sessBBBB")[1])],
                         [(["knowledge/a.md"], [None]), (["knowledge/b.md"], [None])])

    def testScriptOfOneOfTwoSessionsIsNotSure(self):
        self.hook("prompt", "codexXXX", "codex", prompt="x")
        self.hook("prompt", "sessYYYY", prompt="x")
        self.hook("tool", "sessYYYY", tool_name="Bash", tool_input={"command": "x"})
        self.put("knowledge/a.md", "whose?\n")
        self.hook("stop", "sessYYYY")
        self.assertIn("may be the work of session codex codexXXX, which ran at the same time", self.undo("sessYYYY").stdout)
        self.undo("sessYYYY", "--apply")
        self.assertEqual(self.text("knowledge/a.md"), "whose?\n")
        self.undo("sessYYYY", "--apply", "--force")
        self.assertEqual(self.text("knowledge/a.md"), "old A\n")

    def testAnnouncedEditIsNoDeletion(self):  # its session never came to an end; another one removes the file
        self.hook("tool", "sessDEAD", tool_name="Edit", tool_input={"file_path": str(self.brain / "knowledge/a.md")})
        self.turn("sessREMO", lambda: (self.brain / "knowledge/a.md").unlink())
        self.assertEqual(self.plan("sessREMO")[1]["knowledge/a.md"]["action"], "recreate")

    def testSessionWithoutAShellIsNotSuspected(self):
        self.hook("prompt", "sessREAD", prompt="x")
        self.turn("sessWORK", lambda: self.put("knowledge/a.md", "script\n"))
        self.assertNotIn("conflict", self.plan("sessWORK")[1]["knowledge/a.md"])

    def testLaterSessionIsAConflictInBothDirections(self):
        self.write("sessOLD1", "knowledge/a.md", "one\n")
        self.write("sessNEW1", "knowledge/a.md", "two\n")
        self.assertIn("changed later by session claude sessNEW1", self.plan("sessOLD1")[1]["knowledge/a.md"]["conflict"])
        self.write("sessOLD1", "knowledge/a.md", "three\n")  # it began first, but wrote last
        self.assertIn("changed later by session claude sessOLD1", self.plan("sessNEW1")[1]["knowledge/a.md"]["conflict"])
        self.assertIn("session claude sessNEW1 changed it in between", self.plan("sessOLD1")[1]["knowledge/a.md"]["conflict"])
        self.undo("sessNEW1", "--apply")
        self.assertEqual(self.text("knowledge/a.md"), "three\n")

    def testFolderInTheFilesPlace(self):
        """An empty file gave way to a folder of its name with an empty file in it: taken for a move, undo stopped halfway."""
        self.put("knowledge/x.md", "")

        def swap():
            (self.brain / "knowledge/x.md").unlink()
            self.put("knowledge/x.md/in.md", "")
        self.turn("sessFOLD", swap)
        out = self.undo("sessFOLD", "--apply", "--force").stdout
        self.assertTrue((self.brain / "knowledge/x.md").is_file(), out)
        again = re.search(r"undo (\S+) --apply", out)
        self.assertTrue(again, out)
        self.undo(again[1], "--apply", "--force")
        self.assertTrue((self.brain / "knowledge/x.md/in.md").is_file())

    def testBigFileSwapsPlacesWithAFolder(self):
        """No copy of a big file is kept: undo put the only one in the trash and brought nothing back."""
        (self.brain / "resources").mkdir(exist_ok=True)
        film, folder = self.brain / "resources/film.mp4", self.brain / "resources/old.mp4"
        folder.mkdir()
        for n, path in enumerate((film, folder / "x.mp4"), 1):
            path.write_bytes(bytes(store.MAX_COPY + n))

        def swap():
            for path, inside in ((film, True), (folder / "x.mp4", False)):
                path.rename(self.brain / "resources/t")
                (path.mkdir if inside else folder.rmdir)()
                (self.brain / "resources/t").rename(path / "film.mp4" if inside else folder)
        self.turn("sessBIGF", swap)
        out = self.undo("sessBIGF", "--apply", "--force").stdout
        self.assertTrue((film / "film.mp4").is_file() and folder.is_file(), out)
        self.assertIn("nothing to undo", out)

    def testSystemFoldersAreNotRecorded(self):
        self.turn("sessSYST", lambda: (self.put(".brain/x.txt", "x"), self.put("trash/y.md", "y"), self.put("knowledge/a.md", "z")))
        self.assertEqual(list(self.plan("sessSYST")[1]), ["knowledge/a.md"])

    def testBrainCommandsAnnounceThemselves(self):
        from tasks import tasks  # noqa: PLC0415
        self.hook("prompt", "codexZZZ", "codex", prompt="x")  # also with another session at work
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sessFFFF1234"}):
            rel = tasks.add(self.brain, "Journaled task")
        item = self.plan("sessFFFF")[1][rel]
        self.assertEqual((item["action"], item.get("conflict")), ("trash", None))

    def testTheUsersWritesWhileAnAgentWorks(self):
        from capture import capture  # noqa: PLC0415
        noAgent = mock.patch.dict(os.environ)
        with noAgent:
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            self.hook("prompt", "sessEDIT", prompt="x")
            self.write("sessEDIT", "knowledge/agent.md", "agent\n")
            self.put("knowledge/a.md", "typed in another program\n")  # this session uses no shell: it cannot be its work
            self.hook("tool", "sessEDIT", tool_name="Bash", tool_input={"command": "x"})
            capture.capture(self.brain, "an idea in a terminal")
            self.hook("prompt", "codexCAP", "codex", prompt="x")
            with mock.patch.object(journal, "WRITER", "you"), mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sessEDIT"}):
                capture.captureSelection(self.brain, [], "an idea", [], [{"png": b"x", "label": "image"}])  # the window
            self.hook("stop", "sessEDIT")
            self.hook("stop", "codexCAP", "codex")
        self.assertEqual(len(list((self.brain / "inbox").iterdir())), 3)
        self.assertEqual({s["session"]: list(s["files"]) for s in journal.sessions(self.brain)},
                         {"sessEDIT": ["knowledge/agent.md"], "codexCAP": []})

    def testBrainsOwnWritesAreNoSessionsWork(self):
        self.hook("prompt", "codexSSS", "codex", prompt="x")
        self.put("knowledge/mine.md", "codex\n")
        with journal.others(self.brain, "sync"):
            self.put("knowledge/a.md", "from the other machine\n")
            self.hook("prompt", "sessOTHR", prompt="x")  # a hook that looks meanwhile
            self.put("knowledge/remote.md", "from the other machine\n")
        self.hook("stop", "codexSSS", "codex")
        self.assertEqual(list(self.plan("codexSSS")[1]), ["knowledge/mine.md"])

    def testParallelEditsKeepEveryFile(self):  # an agent edits several files in one step: one process each, no record yet
        rels = [f"knowledge/n{i}.md" for i in range(8)]
        for rel in rels:
            self.put(rel, f"old {rel}\n")
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda rel: self.hook("tool", "sessPPPP", tool_name="Write", tool_input={
                "file_path": str(self.brain / rel), "content": "x"}), rels))
        for rel in rels:
            self.put(rel, "new\n")
        s, items = self.plan("sessPPPP")
        self.assertEqual(sorted(items), rels)
        journal.apply(self.brain, s, list(items.values()))
        for rel in rels:
            self.assertEqual(self.text(rel), f"old {rel}\n")

    def testPathsAsAgentsWriteThem(self):
        want = "knowledge/a.md"
        self.assertEqual(journal.relIn(self.brain, "knowledge/a.md", str(self.brain)), want)
        self.assertIsNone(journal.relIn(self.brain, "../x.md", str(self.brain)))
        self.assertIsNone(journal.relIn(self.brain, str(self.brain / ".brain" / "x")))
        if os.name == "nt":
            full = str(self.brain / "knowledge" / "a.md")
            self.assertEqual(journal.relIn(self.brain, "/" + full[0].lower() + full[2:].replace("\\", "/")), want)
            self.assertEqual(journal.relIn(self.brain, full.upper()), want)  # the name on the disk

    def testDefaultIsTheAgentsOwnSession(self):
        self.write("sessMINE", "knowledge/a.md", "mine\n")
        self.write("sessLAST", "knowledge/b.md", "other\n")
        with mock.patch.object(journal, "WRITER", "web"):
            journal.fromEnvironment(self.brain, ["knowledge/w.md"])
            self.put("knowledge/w.md", "web\n")
        self.assertEqual(journal.find(self.brain, None)["session"], "sessLAST")
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "sessMINE-1234"}):
            self.assertEqual(journal.find(self.brain, None)["session"], "sessMINE")


class TestContent(Brain):
    def testByteForByteWithGitSettingsAgainstIt(self):
        blobs = {"knowledge/crlf.md": b"a\r\nb\r\n", "knowledge/mixed.md": b"a\r\nb\n\xff\xfe\x00", "projects/x.bin": bytes(range(256)) * 40,
                 "knowledge/empty.md": b"", "knowledge/ders \u015f\u0131\u011f.md": "\u015f\u0131\u011f\n".encode("cp1254"),
                 "projects/repo/inner.md": b"in a nested repository\r\n", "projects/repo/.git/HEAD": b"ref: x\n"}
        for rel, data in blobs.items():
            self.put(rel, data)
        self.put(".gitattributes", "* text=auto eol=lf\n")
        self.put(".gitignore", "*\n")
        before = self.files()

        def work():
            for rel in blobs:
                if ".git/" not in rel:
                    (self.brain / rel).unlink()
            self.put("knowledge/a.md", "x")
        self.turn("sessBYTE", work)
        self.undo("sessBYTE", "--apply")
        self.assertEqual(self.files(), before)

    def testPrivateIsNeverCopiedOrNamed(self):
        self.put("private/mine.md", "zzSecret one\n")
        self.put("projects/p/private/deep.md", "zzSecret two\n")

        def work():
            self.put("private/mine.md", "zzSecret changed\n")
            self.put("private/new.md", "zzSecret new\n")
            (self.brain / "projects/p/private/deep.md").unlink()
            self.put("knowledge/a.md", "agent\n")
        self.turn("codexPRV", work, "codex")
        out = self.undo("codexPRV", "--diff").stdout
        self.assertIn("3 files in private/ changed in that time too: not kept, not shown, not touched", out)
        self.assertFalse(any(n in out for n in ("mine.md", "new.md", "deep.md", "zzSecret")), out)
        self.assertIn("-agent", out)
        self.assertIn("+old A", out)
        self.undo("codexPRV", "--apply", "--force")
        self.assertEqual((self.text("private/mine.md"), self.text("private/new.md")), ("zzSecret changed\n", "zzSecret new\n"))
        with store.Store(self.brain) as st:
            datas = [st.content(h) for (h,) in st.rows("SELECT hash FROM blob")]
        self.assertTrue(datas)
        self.assertFalse(any(b"zzSecret" in d for d in datas))

    def testNoteMadePrivateStaysThere(self):
        """Its text came back beside the private note, and the preview showed it to the agent."""
        self.put("knowledge/b.md", "zzSecret of B\n")
        self.turn("sessEDIT", lambda: self.put("knowledge/a.md", "zzSecret edited\n"))

        def work():
            (self.brain / "private").mkdir(exist_ok=True)
            os.rename(self.brain / "knowledge/a.md", self.brain / "private/a.md")
            self.put("private/a.md", "zzSecret edited, and more\n")
            os.rename(self.brain / "knowledge/b.md", self.brain / "private/other.md")
        self.turn("sessHIDE", work)
        for sid in ("sessHIDE", "sessEDIT"):
            out = self.undo(sid, "--diff").stdout
            self.assertIn("knowledge/a.md  (it was deleted)\n                not without --force: it went to private/", out)
            self.assertNotIn("zzSecret", out)
            self.undo(sid, "--apply")
            self.assertFalse((self.brain / "knowledge/a.md").exists() or (self.brain / "knowledge/b.md").exists())

    def testRewrittenAsAPrivateNoteUnderANewName(self):
        """The agent writes private/private-<date>.md first and deletes the old note minutes later: name, size and time all differ."""
        self.put("knowledge/a.md", "# diet\nzzSecret one\nzzSecret two\n\n<!-- brain:related start: written by brain, edits here are replaced -->\n"
                                   "## Related\n- [[b]]\n<!-- brain:related end -->\n")

        def work():
            self.put("private/private-2026-12-23.md", "# health\nzzSecret one\nzzSecret two\n")
            (self.brain / "knowledge/a.md").unlink()
        self.turn("sessHIDE", work)
        with store.Store(self.brain) as st:
            st.con.execute("UPDATE change SET time=time+300 WHERE rel='knowledge/a.md' AND new=''")
        out = self.undo("sessHIDE", "--diff").stdout
        self.assertIn("not without --force: it went to private/", out)
        self.assertNotIn("zzSecret", out)
        self.undo("sessHIDE", "--apply")
        self.assertFalse((self.brain / "knowledge/a.md").exists())

    def testPartOfItWentToPrivate(self):
        """Into a private note that was there before, the old note gone or with a word where it went."""
        self.put("private/vault.md", "# vault\nold\n")
        for n, left in enumerate(("", "# bank\nmoved to [[vault]]\n")):
            self.put("knowledge/a.md", "# bank\n\nzzSecret number 5555\nopen till five\nsecond floor\n")

            def work(left=left):
                self.put("private/vault.md", "# vault\nold\n- zzSecret number 5555\n")
                self.put("knowledge/a.md", left) if left else (self.brain / "knowledge/a.md").unlink()
            self.turn(f"sessPAR{n}", work)
            out = self.undo(f"sessPAR{n}", "--diff").stdout
            self.assertIn("not without --force: it went to private/", out)
            self.assertNotIn("zzSecret", out)
            self.put("private/vault.md", "# vault\nold\n")

    def testTheUserPutItInPrivateLongBefore(self):
        """The user copies it there, an agent deletes the old note later; also a file that is no .md, and one from before the record."""
        for n, rel in enumerate(("private/vault.md", "private/keys.txt")):
            self.put("knowledge/a.md", f"# router\nzzSecret of the router {n}\n")
            self.put(rel, f"other\nzzSecret of the router {n}\n")
            self.turn(f"sessOLD{n}", lambda: self.put("knowledge/c.md", f"c{n}\n"))
            with store.Store(self.brain) as st:
                st.con.execute("UPDATE change SET time=time-600")
            self.turn(f"sessDEL{n}", lambda: (self.brain / "knowledge/a.md").unlink())
            out = self.undo(f"sessDEL{n}", "--diff").stdout
            self.assertIn("not without --force: it went to private/", out)
            self.assertNotIn("zzSecret", out)

    def testWhatTheWebPageMadeInPrivateIsNotNamed(self):
        self.turn("sessAAAA", lambda: self.put("knowledge/a.md", "a\n"))
        with mock.patch.object(journal, "WRITER", "web"):
            WebStore(self.brain).write("private/bankName.md", "# x\n", "web")
        web = f"web-{datetime.now():%Y%m%d}"
        out = self.undo(web).stdout + self.undo(web, "--apply").stdout
        self.assertIn("to trash/   a file in private/  (new)", out)
        self.assertIn("a file in private/: made by the session, moved to trash/", out)
        self.assertNotIn("bankName", out)
        self.assertFalse((self.brain / "private/bankName.md").exists())

    def testOpenPrivateFileIsNotNamed(self):
        """A program holds the file: the system's message has its whole path."""
        with mock.patch.object(journal, "WRITER", "web"):
            WebStore(self.brain).write("private/bankName.md", "# x\n", "web")
        session = journal.find(self.brain, f"web-{datetime.now():%Y%m%d}")
        items, path = journal.plan(self.brain, session), str(self.brain / "private" / "bankName.md")
        with mock.patch.object(journal, "toTrash", side_effect=PermissionError(13, "in use", path, 32, path)):
            said = [cli.told(line, items) for line in journal.apply(self.brain, session, items, True)]
        self.assertTrue(said[0].startswith("failed a file in private/: "), said)
        self.assertNotIn("bankName", str(said))

    def testAnotherPrivateNoteIsNoReason(self):
        """A note of the same length or name in private/, made at another time, kept a deleted note from coming back."""
        self.put("projects/old/index.md", "the index\n")
        old = self.text("knowledge/a.md")
        self.turn("sessGONE", lambda: [(self.brain / rel).unlink() for rel in ("knowledge/a.md", "projects/old/index.md")])
        with store.Store(self.brain) as st:
            st.con.execute("UPDATE change SET time=time-60")
        self.put("private/x.md", "x" * len(old))
        self.put("private/bank/index.md", "another one, longer\n")
        self.turn("sessLATE", lambda: self.put("knowledge/c.md", "c\n"))
        self.undo("sessGONE", "--apply")
        self.assertEqual((self.text("knowledge/a.md"), self.text("projects/old/index.md")), (old, "the index\n"))

    def testBrainCommandsOfALaterAntigravityAnswer(self):
        self.hook("start", "agysLATE", "antigravity")
        self.hook("stop", "agysLATE", "antigravity")
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
            self.assertEqual(run("task", "add", "made by agy", "--brain", str(self.brain)).returncode, 0)
        self.hook("stop", "agysLATE", "antigravity")
        self.assertIn("to trash/   tasks/task-", self.undo("agysLATE").stdout)

    def testMovedOnBySomebodyElseIsNotMadeTwice(self):
        self.turn("sessMOVE", lambda: os.rename(self.brain / "knowledge/a.md", self.brain / "projects/moved.md"))
        self.turn("sessNEXT", lambda: os.rename(self.brain / "projects/moved.md", self.brain / "projects/moved2.md"))
        out = self.undo("sessMOVE", "--apply").stdout
        self.assertIn("it went to projects/moved.md, changed later by session claude sessNEXT", out)
        self.assertFalse((self.brain / "knowledge/a.md").exists())
        self.assertTrue((self.brain / "projects/moved2.md").exists())

    def testPrivateMovedOutGoesBackIn(self):  # there is no copy: the file itself must not get lost
        self.put("private/mine.md", "zzSecret\n")
        self.turn("sessOUTT", lambda: os.rename(self.brain / "private/mine.md", self.brain / "knowledge/open.md"))
        self.assertNotIn("private/mine", self.undo("sessOUTT").stdout)
        self.undo("sessOUTT", "--apply")
        self.assertEqual(self.text("private/mine.md"), "zzSecret\n")
        self.assertFalse((self.brain / "knowledge/open.md").exists())

    def testPrivateExactWrite(self):
        self.put("private/keys.md", "zzSecret\n")
        self.write("sessVVVV", "private/keys.md", "changed\n")
        self.write("sessVVVV", "private/made.md", "made\n")
        items = self.plan("sessVVVV")[1]
        self.assertEqual({rel: i["action"] for rel, i in items.items()}, {"private/keys.md": "skip", "private/made.md": "trash"})

    def testPathsLongerThanWindowsLikes(self):
        near = "knowledge/" + "n" * (236 - len(str(self.brain))) + ".md"  # fits, its copy in trash/<stamp>/ does not
        deep = "knowledge/" + "/".join(["d" * 60] * 4) + "/x.md"
        full = lambda rel: Path(store.fsUtil.longPath(self.brain / rel))  # noqa: E731
        for rel in (near, deep):
            full(rel).parent.mkdir(parents=True, exist_ok=True)
            full(rel).write_bytes(b"old\r\n")

        def work():
            full(near).write_bytes(b"changed")
            full(deep).unlink()
            full(deep.replace("x.md", "new.md")).write_bytes(b"new")
        self.turn("sessDEEP", work)
        try:
            self.assertEqual(self.undo("sessDEEP", "--apply").returncode, 0)
            self.assertEqual([full(r).read_bytes() for r in (near, deep)], [b"old\r\n"] * 2)
            self.assertFalse(full(deep.replace("x.md", "new.md")).exists())
            kept = [p.read_bytes() for p in full("trash").rglob("*") if p.is_file()]
            self.assertEqual(sorted(kept), [b"changed", b"new"])
        finally:
            for top in ("knowledge", "trash"):
                shutil.rmtree(full(top))
                (self.brain / top).mkdir()

    def testNoTextIsNotCompared(self):
        self.put("projects/long.md", "a\n" * (cli.LINES + 1))
        self.put("projects/x.bin", b"\0\1")
        self.turn("sessLONG", lambda: (self.put("projects/long.md", "b\n"), self.put("projects/x.bin", b"\0\2")))
        out = self.undo("sessLONG", "--diff").stdout
        self.assertIn("put back    projects/long.md  (changed)", out)
        self.assertIn("put back    projects/x.bin  (changed)", out)

    def testBigFiles(self):
        with mock.patch.object(store, "MAX_COPY", 1000):
            self.put("projects/big.bin", b"x" * 2000)
            self.put("projects/big2.bin", b"y" * 2000)
            with store.Store(self.brain) as st:
                st.scan([])
                me = journal.sessionOf(st, "codex", "sessBIGG")
            os.rename(self.brain / "projects/big.bin", self.brain / "projects/moved.bin")
            (self.brain / "projects/big2.bin").unlink()
            self.put("projects/new.bin", b"z" * 2000)
            with store.Store(self.brain) as st:
                st.scan([me])
                self.assertFalse(st.rows("SELECT 1 FROM blob WHERE LENGTH(data)>500"))
            s, items = self.plan("sessBIGG")
            self.assertEqual({r: i["action"] for r, i in items.items()},
                             {"projects/big2.bin": "skip", "projects/moved.bin": "move", "projects/new.bin": "trash"})
            journal.apply(self.brain, s, list(items.values()))
        self.assertEqual((self.brain / "projects/big.bin").read_bytes(), b"x" * 2000)

    def testSameSizeSameMoment(self):  # an editor may write twice within the clock's step
        with store.Store(self.brain) as st:
            st.scan([])
        path = self.brain / "knowledge/a.md"
        times = path.stat()
        path.write_bytes(b"new A\n")
        os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))
        with store.Store(self.brain) as st:
            st.scan(["x-y"])
            self.assertEqual(len(st.rows("SELECT 1 FROM change")), 1)

    def testChangedBetweenPreviewAndApply(self):
        self.turn("sessLATE", lambda: self.put("knowledge/a.md", "agent\n"))
        s, items = self.plan("sessLATE")
        self.put("knowledge/a.md", "the user, just now\n")
        self.assertIn("changed just now", "\n".join(journal.apply(self.brain, s, list(items.values()))))
        self.assertEqual(self.text("knowledge/a.md"), "the user, just now\n")

    @unittest.skipUnless(os.name == "nt", "Windows locks open files")
    def testFileHeldByAnotherProgram(self):
        import ctypes  # noqa: PLC0415
        k = ctypes.WinDLL("kernel32")
        k.CreateFileW.restype = ctypes.c_void_p
        self.turn("sessHELD", lambda: (self.put("knowledge/a.md", "agent\n"), self.put("knowledge/n.md", "new\n")))
        handles = [k.CreateFileW(str(self.brain / "knowledge" / n), 0x80000000, 1, None, 3, 0, None) for n in ("a.md", "n.md")]
        try:  # others may read it, not write or delete it
            r = self.undo("sessHELD", "--apply")
            self.assertEqual(r.returncode, 1)
            self.assertIn("failed knowledge/a.md", r.stdout)
            self.assertIn("failed knowledge/n.md", r.stdout)
            self.assertEqual((self.text("knowledge/a.md"), self.text("knowledge/n.md")), ("agent\n", "new\n"))
        finally:
            for h in handles:
                k.CloseHandle(ctypes.c_void_p(h))
        self.assertEqual(self.undo("sessHELD", "--apply").returncode, 0)
        self.assertEqual(self.text("knowledge/a.md"), "old A\n")


class TestStore(Brain):
    def testNoTimeToRead(self):  # the first look at a big brain: known at once, copied bit by bit
        for i in range(5):
            self.put(f"knowledge/n{i}.md", f"{i}\n")
        self.put("knowledge/changed.md", "before\n")
        with store.Store(self.brain) as st:
            st.scan([], limit=-1)
            self.assertGreater(st.left, 5)
            who = journal.sessionOf(st, "codex", "sessTIME")
        self.put("knowledge/changed.md", "after\n")
        with store.Store(self.brain) as st:
            st.scan([who], limit=-1)
        journal.tidy(self.brain)
        with store.Store(self.brain) as st:
            self.assertEqual([r for r, s in st.rows("SELECT rel, state FROM file") if store.noCopy(s)], [])
            self.assertEqual(len(st.rows("SELECT 1 FROM change")), 1)
        item = self.plan("sessTIME")[1]["knowledge/changed.md"]
        self.assertEqual((item["action"], item.get("conflict")), ("skip", None))
        self.assertIn("no copy is kept", item["why"])

    def testUnreadableFolderIsNoDeletion(self):
        self.put("projects/p/n.md", "n\n")
        with store.Store(self.brain) as st:
            st.scan([])
            real = os.scandir

            def refuse(folder):
                if str(folder).endswith("p"):
                    raise PermissionError(folder)
                return real(folder)
            with mock.patch.object(store.os, "scandir", refuse):
                st.scan(["x-y"])
            self.assertEqual(st.rows("SELECT rel FROM change"), [])
            with mock.patch.object(store.os, "scandir", side_effect=PermissionError), self.assertRaises(PermissionError):
                st.scan(["x-y"])

    def testKilledMidwayLeavesNoLock(self):
        code = ("import sys, os; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from undo import store\n"
                "st = store.Store(Path(sys.argv[2])).__enter__(); st.scan([]); print('in', flush=True); sys.stdin.read()")
        p = subprocess.Popen([sys.executable, "-c", code, str(RUNTIME), str(self.brain)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.assertEqual(p.stdout.readline().strip(), b"in")
        p.kill()
        p.communicate()
        start = time.monotonic()
        with store.Store(self.brain) as st:
            self.assertEqual(st.rows("SELECT 1 FROM file"), [])  # nothing half done
            st.scan([])
        self.assertLess(time.monotonic() - start, 2.5)

    def testDamagedFileStartsAgain(self):
        self.write("sessDAMG", "knowledge/a.md", "x\n")
        file = store.root(self.brain) / store.FILE
        for name in (store.FILE + "-wal", store.FILE + "-shm"):
            (file.parent / name).unlink(missing_ok=True)
        file.write_bytes(b"not a database" * 500)
        self.turn("sessNEXT", lambda: self.put("knowledge/a.md", "y\n"))
        self.assertEqual(self.plan("sessNEXT")[1]["knowledge/a.md"]["action"], "restore")

    def testUndoSaysThatTheRecordIsInUse(self):
        self.write("sessLOCK", "knowledge/a.md", "x\n")
        with store.Store(self.brain), mock.patch.object(journal, "Store", lambda brain, wait=0: store.Store(brain, 0.1)), \
                redirect_stdout(io.StringIO()) as out:
            self.assertEqual(cli.run(self.brain, None, True, False, False, False), 1)
        self.assertIn("in use", out.getvalue())
        self.assertEqual(self.text("knowledge/a.md"), "x\n")

    def testBusyFileNeverStopsAHook(self):
        with store.Store(self.brain) as st:
            st.scan([])
        con = sqlite3.connect(store.root(self.brain) / store.FILE, isolation_level=None)
        con.execute("BEGIN IMMEDIATE")
        try:
            start = time.monotonic()
            self.hook("prompt", "sessBUSY", prompt="x")
            self.assertLess(time.monotonic() - start, 12)
        finally:
            con.execute("ROLLBACK")
            con.close()

    def testOldChangesAndCopiesGo(self):
        for text in ("one\n", "two\n"):
            self.turn("sessAGED", lambda t=text: self.put("knowledge/a.md", t))
        with store.Store(self.brain) as st:
            count = lambda: st.rows("SELECT COUNT(*) FROM blob")[0][0]  # noqa: E731
            full = count()
            st.con.execute("UPDATE change SET time=time-? WHERE id=1", (store.KEEP_DAYS * 86400 + 60,))
            st.prune()
            self.assertEqual(count(), full - 1)
            with mock.patch.object(store, "HISTORY_MAX", 0):
                st.prune()
            self.assertEqual(st.rows("SELECT 1 FROM change"), [])
            self.assertEqual(count(), len(set(st.rows("SELECT state FROM file"))))
            st.con.execute("UPDATE session SET seen=0")
            st.prune()
            self.assertEqual(st.rows("SELECT 1 FROM session"), [])

    def testTidyRemovesOldJournalsAndDeletedBrains(self):
        base, old = store.root(self.brain).parent, time.time() - (store.KEEP_DAYS + 1) * 86400
        mine = store.root(self.brain)
        dirs = {n: base / n for n in ("aaaaaaaaaaaa", "bbbbbbbbbbbb", "cccccccccccc", "dddddddddddd")}
        journals = [mine / "2026-12-01-1000-claude-old00000", mine / "2026-12-20-1000-codex-new00000", dirs["aaaaaaaaaaaa"] / "s"]
        for d in [*dirs.values(), *journals]:
            d.mkdir(parents=True)
        for d in journals:
            (d / "journal.json").write_text("{}", encoding="utf-8")
        (dirs["bbbbbbbbbbbb"] / "brain.txt").write_text(str(self.brain.parent / "deleted"), encoding="utf-8")
        (dirs["cccccccccccc"] / "brain.txt").write_text(str(self.brain), encoding="utf-8")
        (dirs["dddddddddddd"] / "brain.txt").write_text(str(self.brain / "no" / "such" / "disk"), encoding="utf-8")
        for d in (journals[0], journals[2], dirs["aaaaaaaaaaaa"]):
            os.utime(d, (old, old))
        journal.tidy(self.brain)
        left = sorted(d.name for d in dirs.values() if d.exists())
        self.assertEqual(left, ["cccccccccccc", "dddddddddddd"])  # a brain on a disk that is not there now stays
        self.assertEqual([d.exists() for d in journals], [False, True, False])
        for d in dirs.values():
            shutil.rmtree(d, ignore_errors=True)

    def testRecordOfADeletedBrainIsNoOtherBrain(self):  # brain delete: may the whole data folder go?
        from install import remove  # noqa: PLC0415
        dead = store.root(self.brain).parent / "bbbbbbbbbbbb"
        dead.mkdir(parents=True)
        try:
            with mock.patch.object(remove, "KEYED", ("undo",)):
                self.assertTrue(remove.otherBrains(self.brain))
                (dead / "brain.txt").write_text(str(self.brain.parent / "deleted"), encoding="utf-8")
                self.assertFalse(remove.otherBrains(self.brain))
        finally:
            shutil.rmtree(dead)

    def testTrialRecordsNothing(self):  # deploy --trial runs the hooks in a copy of the brain
        self.hook("prompt", "sessTRIL", prompt="x", env={"BRAIN_NO_SYNC": "1"})
        self.assertFalse(store.exists(self.brain))

    def testWebWriteIsSettledAfterAMoment(self):
        with mock.patch.object(journal, "WRITER", "web"), mock.patch.object(journal, "SETTLE", 0.05), \
                mock.patch.dict(os.environ):
            os.environ.pop("BRAIN_NO_BACKGROUND")
            journal.fromEnvironment(self.brain, ["knowledge/a.md"])
            self.put("knowledge/a.md", "web\n")
            for t in [t for t in threading.enumerate() if isinstance(t, threading.Timer)]:
                t.join(10)
        self.put("knowledge/a.md", "the user in another program\n")
        item = self.plan(f"{time.strftime('%Y%m%d')}")[1]["knowledge/a.md"]
        self.assertIn("changed later by you", item["conflict"])


@unittest.skipUnless(shutil.which("git"), "no git")
class TestWithSync(SyncCase):
    def testWhatTheOtherMachineSentIsNotTakenBack(self):
        write(self.a, "knowledge/both.md", "one\ntwo\nthree\n")
        sync.syncNow(self.a)
        sync.syncNow(self.b)
        data = {"session_id": "codexNET", "cwd": str(self.a)}
        journal.prompted(self.a, "codex", data)
        write(self.a, "knowledge/agent.md", "agent\n")
        write(self.a, "knowledge/both.md", "one, agent\ntwo\nthree\n")
        write(self.b, "knowledge/remote.md", "remote\n")
        write(self.b, "knowledge/both.md", "one\ntwo\nthree, remote\n")
        sync.syncNow(self.b)
        sync.syncNow(self.a)  # the background service, in the middle of the turn
        self.assertEqual(read(self.a, "knowledge/both.md"), "one, agent\ntwo\nthree, remote\n")
        journal.stopped(self.a, "codex", data)
        s = journal.find(self.a, "codexNET")
        out = "\n".join(journal.apply(self.a, s, journal.plan(self.a, s)))
        self.assertIn("skipped knowledge/both.md: changed later by sync (another machine)", out)
        self.assertEqual([read(self.a, "knowledge/" + n) for n in ("remote.md", "both.md")],
                         ["remote\n", "one, agent\ntwo\nthree, remote\n"])
        self.assertFalse((self.a / "knowledge/agent.md").exists())

    def testAnEditThatNeverCameDoesNotOwnWhatSyncBrings(self):
        write(self.a, "knowledge/x.md", "one\ntwo\n")
        sync.syncNow(self.a)
        sync.syncNow(self.b)
        data = {"session_id": "claudeSID", "cwd": str(self.a)}
        journal.prompted(self.a, "claude", data)
        journal.preToolUse({**data, "tool_name": "Edit", "tool_input": {"file_path": str(self.a / "knowledge/x.md")}}, self.a)
        write(self.b, "knowledge/x.md", "one\ntwo\nfrom the server\n")
        sync.syncNow(self.b)
        sync.syncNow(self.a)
        self.assertEqual(self.owners("knowledge/x.md"), ["sync"])
        write(self.a, "knowledge/x.md", "ONE\ntwo\nfrom the server\n")  # the user said yes later
        journal.stopped(self.a, "claude", data)
        self.assertEqual([w.split("-")[-1] for w in self.owners("knowledge/x.md")], ["sync", "claudeSI"])

    def owners(self, rel):
        with store.Store(self.a) as st:
            return [who for (who,) in st.rows("SELECT who FROM change WHERE rel=? ORDER BY id", rel)]

    def testWhatAnAgentDoesWhileBrainWritesIsItsOwn(self):
        for rel in ("a", "b", "c"):
            write(self.a, f"knowledge/{rel}.md", f"{rel}\n")
        data = {"session_id": "codexTWO", "cwd": str(self.a)}
        journal.started(self.a, "codex", data)
        journal.prompted(self.a, "codex", data)
        with journal.others(self.a, "links", ["knowledge/a.md"]) as touched:
            write(self.a, "knowledge/a.md", "a\nrelated\n")
            (self.a / "knowledge/b.md").unlink()
            journal.stopped(self.a, "codex", data)  # its look at the brain, in the middle
            write(self.a, "knowledge/new.md", "a conflict copy\n")
            touched.add("knowledge/new.md")
        self.assertEqual(self.owners("knowledge/a.md"), ["links"])
        self.assertEqual([w.split("-")[-1] for w in self.owners("knowledge/b.md")], ["codexTWO"])
        self.assertEqual(self.owners("knowledge/new.md"), ["links"])
        with store.Store(self.a) as st:
            self.assertEqual(st.rows("SELECT * FROM claim"), [])

    def testBrainsLinksAreNoConflict(self):
        """The links pass runs after every session; "undo what the last session did" must not need --force for that."""
        data = {"session_id": "codexFOR", "cwd": str(self.a)}
        for rel in ("a", "b"):
            write(self.a, f"knowledge/{rel}.md", "one\n")
        journal.started(self.a, "codex", data)
        journal.prompted(self.a, "codex", data)
        for rel in ("a", "b", "new"):
            write(self.a, f"knowledge/{rel}.md", "agent\n")
        journal.stopped(self.a, "codex", data)
        rels = [f"knowledge/{rel}.md" for rel in ("a", "b", "new")]
        with journal.others(self.a, "links", rels):
            for rel in rels:
                write(self.a, rel, "agent\nrelated\n")
        write(self.a, "knowledge/b.md", "agent\nrelated\nmine\n")  # this one the user changed too
        s = journal.find(self.a, "codexFOR")
        items = {i["rel"]: i for i in journal.plan(self.a, s)}
        self.assertEqual([bool(items[rel].get("conflict")) for rel in rels], [False, True, False])
        journal.apply(self.a, s, list(items.values()))
        self.assertEqual((read(self.a, rels[0]), (self.a / rels[2]).exists(), read(self.a, rels[1])), ("one\n", False, "agent\nrelated\nmine\n"))

    def testASyncTurnInTheMiddleOfAnUndo(self):
        data = {"session_id": "codexTRE", "cwd": str(self.a)}
        for n in range(4):
            write(self.a, f"knowledge/n{n}.md", "one\n")
        journal.started(self.a, "codex", data)
        journal.prompted(self.a, "codex", data)
        for n in range(4):
            write(self.a, f"knowledge/n{n}.md", "one, agent\n")
        journal.stopped(self.a, "codex", data)
        s, real, calls = journal.find(self.a, "codexTRE"), journal.toTrash, []

        def slow(*args):
            calls.append(args[1])
            if len(calls) == 1:
                write(self.a, "knowledge/n3.md", "one, agent\nfrom the server\n")
            return real(*args)
        with mock.patch.object(journal, "toTrash", slow):
            out = "\n".join(journal.apply(self.a, s, journal.plan(self.a, s)))
        self.assertIn("skipped knowledge/n3.md: it was changed just now", out)
        self.assertEqual(read(self.a, "knowledge/n3.md"), "one, agent\nfrom the server\n")
        self.assertEqual(read(self.a, "knowledge/n2.md"), "one\n")


if __name__ == "__main__":
    unittest.main()
