"""brain sync: two machines (two clones) and a bare repo as the remote; real git, real concurrent writers."""

import contextlib
import io
import json
import os
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from tests import helpers, ready  # noqa: F401

from clients import agents  # noqa: E402
from sync import drive, git as git_, hooks, oldRebase, service, sync  # noqa: E402
from sync import cli as syncCli  # noqa: E402
from doctor import doctor  # noqa: E402
from trash import trash  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


def write(brain: Path, rel: str, text: str) -> None:
    p = brain / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("utf-8"))


def read(brain: Path, rel: str) -> str:
    return (brain / rel).read_bytes().decode("utf-8")


def twoMachines(root: Path) -> None:
    """pc (the first machine, with a few notes) and server (its clone), sync on in both, over remote.git."""
    remote, a, b = root / "remote.git", root / "pc", root / "server"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    write(a, "AGENTS.md", "# brain\n")
    write(a, "memory/profile.md", "# Profile\nname: test\n")
    write(a, "diary/diary-2026-12-16.md", "# 2026-12-16\n")
    write(a, ".claude/settings.json", "{}\n")  # machine-local: never synced
    setMachine(a, "pc")
    sync.init(a, str(remote))
    subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "-q", str(remote), str(b)], check=True)
    setMachine(b, "server")
    sync.turnOn(b)


def setMachine(brain: Path, name: str) -> None:
    cfg = sync.config(brain)
    cfg["machine"] = name
    sync.saveConfig(brain, cfg)


class SyncCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.remote, self.a, self.b = root / "remote.git", root / "pc", root / "server"
        made = ready.copy(ready.first("twoMachines", twoMachines), root)
        for brain in (self.a, self.b):  # switched on just now, not when the copied one was made
            state = sync.state(brain)
            sync.updateState(brain, **{k: v + time.time() - made["at"] for k, v in state.items() if isinstance(v, float)})
        # "code" (a new version came) starts within a turn: a process of its own waits for that turn's end, here it would wait for itself
        self.detach = mock.patch.object(hooks, "background", side_effect=lambda brain, what: None if what == "code" else hooks.runBackground(brain, what))
        self.detach.start()

    def tearDown(self):
        self.detach.stop()
        self.tmp.cleanup()

    def remoteLog(self) -> list[str]:
        return git(self.remote, "log", "--format=%an %s", "main").splitlines()


class TestBasics(SyncCase):
    def testInitPushesAndIgnoresMachineFiles(self):
        files = git(self.remote, "ls-tree", "-r", "--name-only", "main").splitlines()
        self.assertIn("memory/profile.md", files)
        self.assertNotIn(".claude/settings.json", files)
        self.assertFalse((self.a / ".gitattributes").exists() and "union" in read(self.a, ".gitattributes"))
        self.assertTrue(sync.enabled(self.a) and sync.enabled(self.b))

    def testInitRefusesARemoteWithAnotherBrain(self):
        other = Path(self.tmp.name) / "other"
        other.mkdir()
        write(other, "AGENTS.md", "# other\n")
        with self.assertRaises(sync.SyncError):
            sync.init(other, str(self.remote))

    def testAskedAheadIsNotAskedAgain(self):
        """A message of the page: the pull begins before the agent is started, its session start takes what came then."""
        write(self.a, "projects/x/x.md", "# x\n")
        sync.syncNow(self.a)
        with mock.patch.object(sync, "fetch", side_effect=sync.fetch) as fetch:
            hooks.ahead(self.b)
            self.assertEqual((fetch.call_count, read(self.b, "projects/x/x.md")), (1, "# x\n"))
            write(self.b, "notes/mine.md", "of the agent\n")
            hooks.start(self.b)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(git(self.b, "status", "--porcelain"), "")  # what is here is committed all the same
            for began in (time.time() - hooks.FRESH - 1, time.time() + 3600):  # too long ago; a clock that was set back
                sync.updateState(self.b, ahead=began)
                hooks.start(self.b)
            self.assertEqual(fetch.call_count, 3)
            fetch.side_effect = git_.GitError("offline")
            sync.updateState(self.b, ahead=0, lastError=None)
            hooks.ahead(self.b)
            self.assertIsNone(sync.state(self.b).get("lastError"))
            self.assertIn("could not pull", hooks.start(self.b)[0])

    def testStartPullsBeforeWriteAndSays(self):
        write(self.a, "projects/x/README.md", "# x\n")
        sync.syncNow(self.a)
        lines = hooks.start(self.b)
        self.assertEqual(read(self.b, "projects/x/README.md"), "# x\n")
        self.assertTrue(any("took 1 newer" in l for l in lines), lines)

    def testOffAndManualDoNothing(self):
        write(self.a, "plans/a.md", "x\n")
        sync.syncNow(self.a)
        sync.turnOff(self.b)
        self.assertEqual(hooks.start(self.b), [])
        self.assertFalse((self.b / "plans/a.md").exists())
        sync.turnOn(self.b)
        cfg = sync.config(self.b)
        cfg["mode"] = "manual"
        sync.saveConfig(self.b, cfg)
        self.assertEqual(hooks.start(self.b), [])
        self.assertEqual(sync.tick(self.b), "off")

    def testPendingWorkIsOneCommit(self):
        before = len(self.remoteLog())
        for i in range(4):
            write(self.a, f"diary/n{i}.md", f"{i}\n")
            hooks.turnEnd(self.a)
        self.assertEqual(sync.ahead(self.a), 1)
        sync.syncNow(self.a)
        self.assertEqual(len(self.remoteLog()), before + 1)

    def testOfflineStartWorksOnLocalCopy(self):
        git(self.b, "remote", "set-url", "origin", str(Path(self.tmp.name) / "missing.git"))
        lines = hooks.start(self.b)
        self.assertTrue(any("could not pull" in l for l in lines), lines)
        self.assertTrue(sync.state(self.b).get("lastError"))

    def testOldErrorNamesNoPrivateFile(self):
        """An error that a version before 0.26.12 wrote down is shown until the next good turn, by doctor and status too."""
        sync.updateState(self.b, lastError={"time": "2026-12-22 10:00", "message": "cannot read private/Big client/buy it.md: denied"})
        self.assertEqual(sync.state(self.b)["lastError"]["message"], "cannot read a file in private/: denied")
        sync.updateState(self.b, failures=1)
        self.assertNotIn("client", str(sync.status(self.b)["lastError"]))


class TestReasons(unittest.TestCase):
    """git's last line is often only advice ("and the repository exists."): the message says why."""
    ADVICE = ("fatal: Could not read from remote repository.\n\nPlease make sure you have the correct access rights\n"
              "and the repository exists.\n")

    def testTheCauseIsNamed(self):
        added = "Warning: Permanently added 'github.com' (ED25519) to the list of known hosts.\n"
        for err, want in (
                (added + "git@github.com: Permission denied (publickey).\n" + self.ADVICE, "git@github.com: Permission denied (publickey)."),
                ("ssh: Could not resolve hostname x.invalid: Name or service not known\n" + self.ADVICE,
                 "ssh: Could not resolve hostname x.invalid: Name or service not known"),
                ("No ED25519 host key is known for github.com and you have requested strict checking.\nHost key verification failed.\n"
                 + self.ADVICE, "No ED25519 host key is known for github.com and you have requested strict checking.; Host key verification failed."),
                ("remote: Repository not found.\nfatal: repository 'https://x/y.git/' not found\n",
                 "remote: Repository not found.; fatal: repository 'https://x/y.git/' not found"),
                ("fatal: could not read Username for 'https://github.com': terminal prompts disabled\n",
                 "fatal: could not read Username for 'https://github.com': terminal prompts disabled"),
                ("To x\n ! [rejected] main\nerror: failed to push some refs to 'x'\nhint: Updates were rejected\nhint: See the note\n",
                 "! [rejected] main; error: failed to push some refs to 'x'"),
                (self.ADVICE, "fatal: Could not read from remote repository."), ("", ""), ("hint: only this\n", "hint: only this")):
            self.assertEqual(git_.reason(err), want)

    def testNoPrivateNamesInAnyLine(self):
        said = str(git_.GitError(git_.reason("error: open(\"private/Big client.md\"): Permission denied\nerror: unable to index file "
                                             "'private/Big client.md'\nfatal: private/Big client.md failed\nfatal: adding files failed\n")))
        self.assertNotIn("client", said)
        self.assertIn("adding files failed", said)

    def testInitSaysWhy(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            write(brain, "AGENTS.md", "# brain\n")
            with self.assertRaises(git_.GitError) as e:
                sync.init(brain, str(Path(tmp) / "nowhere"))
            self.assertIn("does not appear to be a git repository", str(e.exception))
            self.assertNotIn("and the repository exists", str(e.exception))


class TestMerges(SyncCase):
    def testAppendsOnBothSidesKeepBothLines(self):
        hooks.start(self.b)
        write(self.a, "diary/diary-2026-12-16.md", "# 2026-12-16\n- pc line\n")
        write(self.b, "diary/diary-2026-12-16.md", "# 2026-12-16\n- server line\n")
        sync.syncNow(self.a)
        r = sync.syncNow(self.b)
        self.assertEqual(r["conflicts"], [])
        text = read(self.b, "diary/diary-2026-12-16.md")
        self.assertIn("- pc line", text)
        self.assertIn("- server line", text)
        sync.syncNow(self.a)
        self.assertEqual(read(self.a, "diary/diary-2026-12-16.md"), text)

    def testRealConflictKeepsOursAndCopiesTheirs(self):
        write(self.a, "memory/profile.md", "# Profile\nname: from pc\n")
        write(self.b, "memory/profile.md", "# Profile\nname: from server\n")
        sync.syncNow(self.a)
        r = sync.syncNow(self.b)
        self.assertEqual(len(r["conflicts"]), 1)
        copy = r["conflicts"][0]
        self.assertRegex(copy, r"^memory/profile\.conflict-pc-\d{4}-\d{2}-\d{2}\.md$")
        self.assertEqual(read(self.b, "memory/profile.md"), "# Profile\nname: from server\n")
        self.assertEqual(read(self.b, copy), "# Profile\nname: from pc\n")
        sync.syncNow(self.a)
        self.assertTrue((self.a / copy).is_file())  # the other machine sees the copy too
        self.assertTrue(doctor.CONFLICT_NAME.search(Path(copy).name))
        self.assertEqual(git(self.b, "status", "--porcelain"), "")

    def testEditWinsOverDelete(self):
        write(self.a, "projects/p.md", "v1\n")
        sync.syncNow(self.a)
        sync.syncNow(self.b)
        (self.a / "projects/p.md").unlink()
        write(self.b, "projects/p.md", "v2 edited\n")
        sync.syncNow(self.a)
        sync.syncNow(self.b)
        sync.syncNow(self.a)
        self.assertEqual(read(self.a, "projects/p.md"), "v2 edited\n")

    def testDeleteWinsOverBrainsOwnBlock(self):
        """The links pass of the other machine wrote its block into notes that were deleted or renamed here: nobody edited them."""
        from core.sections import BLOCKS  # noqa: PLC0415
        start, end = BLOCKS["related"]
        for n in ("gone", "old", "kept"):
            write(self.a, f"knowledge/{n}.md", f"# {n}\n\nabout {n}\n")
        sync.syncNow(self.a)
        sync.syncNow(self.b)
        for n in ("gone", "kept"):
            (self.a / f"knowledge/{n}.md").unlink()
        (self.a / "knowledge/old.md").unlink()
        write(self.a, "knowledge/new.md", "# new\n\nabout old\n")
        for n in ("gone", "old", "kept"):
            write(self.b, f"knowledge/{n}.md", f"# {n}\n\nabout {n}\n" + ("one more line\n" if n == "kept" else "")
                  + f"\n{start}\n## Related\n- [[other]]\n{end}\n")
        for brain in (self.a, self.b, self.a):
            sync.syncNow(brain)
        for brain in (self.a, self.b):
            self.assertEqual(sorted(p.name for p in (brain / "knowledge").glob("*.md") if p.name != "index.md"), ["kept.md", "new.md"])
            self.assertIn("one more line", read(brain, "knowledge/kept.md"))

    def testConcurrentWritersLoseNothing(self):
        errors = []

        def worker(brain: Path, tag: str):
            for i in range(5):
                write(brain, f"inbox/{tag}{i}.md", f"{tag} {i}\n")
                for attempt in range(5):
                    try:
                        sync.syncNow(brain)
                        break
                    except Exception as e:  # a lost race is retried, as the tick would
                        if attempt == 4:
                            errors.append(e)
                        time.sleep(0.2)
        threads = [threading.Thread(target=worker, args=(self.a, "pc")),
                   threading.Thread(target=worker, args=(self.b, "server"))]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        sync.syncNow(self.a)
        sync.syncNow(self.b)
        want = {f"inbox/{t}{i}.md" for t in ("pc", "server") for i in range(5)}
        files = set(git(self.remote, "ls-tree", "-r", "--name-only", "main").splitlines())
        self.assertTrue(want <= files, want - files)
        for brain in (self.a, self.b):
            self.assertTrue(all((brain / rel).is_file() for rel in want), brain)


class TestLostAnswer(SyncCase):
    """The remote takes a push, but its answer never comes (line dropped, computer off): what is done next must not be merged with
    our own earlier push as if another machine had written it."""
    NOTE = "# x\n\n- alpha\n- beta\n- gamma\n"

    def push(self, arrives: bool) -> None:
        net = git_.net

        def silent(brain, *args, **kw):
            if not args[-1].endswith(":refs/heads/main"):
                return net(brain, *args, **kw)
            if arrives:
                before = sync.heads(brain)[2]
                self.assertEqual(net(brain, *args, **kw).returncode, 0)
                git(brain, "update-ref", sync.remoteRef(), before)  # git notes the push only when the answer comes
            raise git_.GitError("git push timed out")
        with mock.patch.object(git_, "net", side_effect=silent):
            self.assertTrue(sync.tick(self.b).startswith("error"))

    def setUp(self):
        super().setUp()
        write(self.a, "projects/x/x.md", self.NOTE)
        sync.syncNow(self.a)
        sync.syncNow(self.b)

    def testDeletedLineDoesNotComeBack(self):
        for arrives in (True, False):
            with self.subTest(arrives=arrives):
                write(self.b, "projects/x/x.md", self.NOTE + "- wrong\n")
                self.push(arrives)
                write(self.b, "projects/x/x.md", self.NOTE)
                self.assertEqual(sync.syncNow(self.b)["conflicts"], [])
                sync.syncNow(self.a)
                self.assertEqual([read(m, "projects/x/x.md") for m in (self.a, self.b)], [self.NOTE] * 2)

    def testTrashedNoteDoesNotComeBack(self):
        write(self.b, "projects/x/idea.md", "# idea\nthrow me away\n")
        self.push(True)
        trash.moveOne(self.b, self.b / "projects/x/idea.md")
        sync.syncNow(self.b)
        sync.syncNow(self.a)
        self.assertFalse((self.b / "projects/x/idea.md").exists() or (self.a / "projects/x/idea.md").exists())

    def testFurtherWritingMakesNoConflictCopy(self):
        write(self.b, "projects/x/x.md", self.NOTE + "- one\n")
        self.push(True)
        write(self.a, "diary/a.md", "from a\n")  # the other machine is ahead of it by then
        sync.syncNow(self.a)
        write(self.b, "projects/x/x.md", self.NOTE + "- one more\n- two\n")
        self.push(True)
        write(self.b, "projects/x/x.md", self.NOTE + "- two\n")
        self.assertEqual(sync.syncNow(self.b)["conflicts"], [])
        self.assertEqual(read(self.b, "projects/x/x.md"), self.NOTE + "- two\n")
        self.assertEqual(read(self.b, "diary/a.md"), "from a\n")

    def testWithoutAnswersStaysTwoCommits(self):
        """Work after a push without an answer is again one commit; a turn with nothing new makes none."""
        write(self.b, "diary/n.md", "0\n")
        self.push(False)
        for i in range(3):
            write(self.b, "diary/n.md", f"{i + 1}\n")
            hooks.turnEnd(self.b)
            hooks.turnEnd(self.b)
        self.assertEqual(sync.ahead(self.b), 2)
        self.assertEqual(sync.tick(self.b), "pushed")
        self.assertEqual(sync.ahead(self.b), 0)
        self.assertEqual(git(self.b, "for-each-ref", "refs/brainTried"), "")

    def testWhatNeverGetsThroughCanLeave(self):
        """A file too big for the line: once it is gone, the push no longer carries it."""
        write(self.b, "resources/video.bin", "big\n")
        self.push(False)
        trash.moveOne(self.b, self.b / "resources/video.bin")
        trash.empty(self.b, True)
        write(self.b, "diary/n.md", "work goes on\n")
        self.push(False)  # one more turn that fails: the big file is not in it any more
        self.assertEqual(git(self.b, "log", "--format=", "--name-only", "refs/remotes/origin/main..HEAD", "--", "resources"), "")
        self.assertEqual((sync.tick(self.b), git(self.b, "for-each-ref", "refs/brainTried")), ("pushed", ""))

    def testRefusedCommitIsMadeAnew(self):
        """What the remote refuses for its content must leave the history, or every later push is refused too."""
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_bytes(b"#!/bin/sh\nread old new ref\ncase $ref in refs/heads/main) ;; *) exit 0;; esac\n"
                         b"git log --format= -p $old..$new | grep -q SECRETWORD && exit 1\nexit 0\n")
        hook.chmod(0o755)
        write(self.b, "diary/n.md", "SECRETWORD\n")
        self.assertTrue(sync.tick(self.b).startswith("error"))
        write(self.b, "diary/n.md", "fine\n")
        self.assertEqual(sync.tick(self.b), "pushed")


class TestFirstPush(unittest.TestCase):
    """What the remote refuses in the very first push can leave the history too."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.remote, self.brain = Path(tmp.name) / "remote.git", Path(tmp.name) / "pc"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        hook = self.remote / "hooks" / "pre-receive"
        hook.write_bytes(b"#!/bin/sh\nread old new ref\ncase $ref in refs/heads/main) ;; *) exit 0;; esac\n"
                         b"git log --format= -p --root $new | grep -q SECRETWORD && exit 1\nexit 0\n")
        hook.chmod(0o755)
        write(self.brain, "AGENTS.md", "# brain\n")
        write(self.brain, "n.md", "SECRETWORD\n")

    def testRefusedFirstCommitIsMadeAnew(self):
        with self.assertRaisesRegex(sync.SyncError, "refused"):
            sync.init(self.brain, str(self.remote))
        write(self.brain, "more.md", "work goes on\n")
        self.assertTrue(sync.tick(self.brain).startswith("error"))
        write(self.brain, "n.md", "fine\n")
        self.assertEqual(sync.tick(self.brain), "pushed")
        self.assertEqual(git(self.remote, "rev-list", "--count", "main"), "1")

    def testHistoryOfTheUserIsKept(self):
        git(self.brain, "init", "-q", "-b", "main")
        git(self.brain, "add", "AGENTS.md")
        git(self.brain, "-c", "user.name=me", "-c", "user.email=me@example.com", "commit", "-q", "-m", "mine")
        with self.assertRaises(sync.SyncError):
            sync.init(self.brain, str(self.remote))
        write(self.brain, "n.md", "fine\n")
        sync.tick(self.brain)
        self.assertIn("mine", git(self.brain, "log", "--format=%s"))

    def testHistoryOfACloneIsKept(self):
        """A new computer: cloned, then given another address before its first turn."""
        write(self.brain, "n.md", "fine\n")
        sync.init(self.brain, str(self.remote))
        write(self.brain, "n.md", "fine again\n")
        sync.tick(self.brain)
        clone, other = self.brain.with_name("clone"), self.brain.with_name("other.git")
        subprocess.run(["git", "clone", "-q", str(self.remote), str(clone)], check=True)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(other)], check=True)
        sync.init(clone, str(other))
        self.assertGreater(int(git(other, "rev-list", "--count", "main")), 1)

    def testHistoryIsKeptWhenTheRemoteIsMadeAnew(self):
        write(self.brain, "n.md", "fine\n")
        sync.init(self.brain, str(self.remote))
        write(self.brain, "n.md", "fine again\n")
        self.assertEqual(sync.tick(self.brain), "pushed")
        git(self.remote, "update-ref", "-d", "refs/heads/main")
        write(self.brain, "n.md", "and again\n")
        self.assertEqual(sync.tick(self.brain), "pushed")
        self.assertEqual(git(self.remote, "rev-list", "--count", "main"), "3")


class TestTurnAndStatus(SyncCase):
    def testOneTurnSendsAndTakes(self):
        write(self.a, "plans/fromPc.md", "pc\n")
        self.assertEqual(sync.tick(self.a), "pushed")
        write(self.b, "inbox/fromServer.md", "server\n")
        self.assertEqual(sync.tick(self.b), "pushed")  # the same turn took pc's change and sent its own
        self.assertEqual(read(self.b, "plans/fromPc.md"), "pc\n")
        self.assertEqual(sync.tick(self.a), "ok")
        self.assertEqual(read(self.a, "inbox/fromServer.md"), "server\n")
        self.assertEqual(sync.ahead(self.a), 0)
        self.assertEqual(sync.ahead(self.b), 0)
        self.assertGreater(sync.state(self.a)["lastSync"], time.time() - 60)

    def testWebWriteGoesOutWithTheNextTurn(self):
        write(self.b, "inbox/phone.md", "from phone\n")  # the web page writes files like anyone else
        self.assertEqual(sync.tick(self.b), "pushed")
        self.assertIn("inbox/phone.md", git(self.remote, "ls-tree", "-r", "--name-only", "main"))

    def testFailedTurnKeepsLastGoodAndRecordsError(self):
        sync.tick(self.a)
        good = sync.state(self.a)["lastSync"]
        git(self.a, "remote", "set-url", "origin", str(Path(self.tmp.name) / "missing.git"))
        self.assertTrue(sync.tick(self.a).startswith("error"))
        self.assertEqual(sync.state(self.a)["lastSync"], good)
        self.assertTrue(sync.state(self.a)["lastError"])

    def testStatusRefIsOutsideHistoryAndSeenByOthers(self):
        before = self.remoteLog()
        sync.tick(self.a)  # first turn: the status ref is due
        self.assertEqual(self.remoteLog(), before)  # nothing to push, and the status ref is not a commit on main
        sync.tick(self.b)
        seen = sync.machines(self.b, sync.config(self.b))
        self.assertEqual([m["machine"] for m in seen], ["pc"])
        self.assertEqual(seen[0]["mode"], "live")
        self.assertFalse(seen[0]["stale"])
        later = time.time() + sync.STALE + 60
        self.assertTrue(sync.machines(self.b, sync.config(self.b), now=later)[0]["stale"])

    def testStatusRefreshedOnlyWhenDue(self):
        sync.tick(self.a)
        first = sync.state(self.a)["lastStatus"]
        sync.tick(self.a)
        self.assertEqual(sync.state(self.a)["lastStatus"], first)  # no push of the status every minute
        cfg = sync.config(self.a)
        self.assertTrue(sync.statusDue({**cfg, "mode": "interval"}, sync.state(self.a), time.time()))
        self.assertTrue(sync.statusDue(cfg, sync.state(self.a), first + sync.STATUS_EVERY))

    def testStatusCarriesDriveAndOldDriveWarns(self):
        cfg = sync.config(self.a)
        sync.saveConfig(self.a, {**cfg, "drive": "gdrive:brain"})
        stamp = time.time() - 3 * 86400
        sync.updateState(self.a, lastDrive={"time": "2026-12-18 16:47", "stamp": stamp, "ok": True})
        sync.publishStatus(self.a, sync.config(self.a))
        sync.fetch(self.b, sync.config(self.b))
        seen = sync.machines(self.b, sync.config(self.b))[0]
        self.assertEqual(seen["drive"]["time"], "2026-12-18 16:47")
        kinds = [(w["kind"], w["machine"]) for w in sync.warnings(self.b)]
        self.assertIn(("drive", "pc"), kinds)  # the server's (here: pc's) stopped backup is seen on the other machine
        sync.updateState(self.a, lastDrive={"time": "now", "stamp": time.time(), "ok": False})
        self.assertTrue(any(w["kind"] == "drive" and w["failed"] for w in sync.warnings(self.a)))

    def testOwnStaleWarning(self):
        self.assertEqual([w for w in sync.warnings(self.a) if w["kind"] == "self"], [])
        later = time.time() + sync.STALE + 3600
        own = [w for w in sync.warnings(self.a, now=later) if w["kind"] == "self"]
        self.assertEqual(len(own), 1)
        self.assertEqual(own[0]["hours"], 5)
        cfg = sync.config(self.a)
        sync.saveConfig(self.a, {**cfg, "mode": "manual"})
        self.assertEqual([w for w in sync.warnings(self.a, now=later) if w["kind"] == "self"], [])

    def testOtherMachineWarnedOnceADayAtSessionStart(self):
        sync.tick(self.a)
        st = sync.state(self.a)
        sync.updateState(self.a, lastSync=time.time() - sync.STALE - 7260)  # pc stopped syncing 6 h ago
        sync.publishStatus(self.a, sync.config(self.a))
        sync.updateState(self.a, lastSync=st["lastSync"])
        first = hooks.start(self.b)
        self.assertTrue(any("pc last synced 6 h ago" in l for l in first), first)
        second = hooks.start(self.b)
        self.assertFalse(any("pc last synced" in l for l in second), second)
        self.assertTrue(any(w["kind"] == "other" for w in sync.warnings(self.b)))  # doctor and web still show it

    def testSessionEndPushes(self):
        write(self.a, "plans/e.md", "x\n")
        hooks.turnEnd(self.a)
        self.assertEqual(sync.ahead(self.a), 1)  # an answer only commits
        hooks.end(self.a)
        self.assertEqual(sync.ahead(self.a), 0)
        self.assertIn("plans/e.md", git(self.remote, "ls-tree", "-r", "--name-only", "main"))


class TestNewCode(SyncCase):
    """The other machine was updated; sync brought its program files."""

    def testHookFilesFollowTheNewVersion(self):
        old = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": f'python "{self.b.as_posix()}/.brain/hooks/stop.py" --agent codex'}]}]},
               "mine": 1}
        write(self.b, ".codex/hooks.json", json.dumps(old))
        write(self.b, ".claude/settings.json", '{"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "python \\"$CLAUDE_PROJECT_DIR/.brain/hooks/stop.py\\""}]}]}}')
        elsewhere = '{"brain": {"Stop": [{"type": "command", "command": "python3 /brain/.brain/hooks/stop.py"}]}}'  # made in a container
        write(self.b, ".agents/hooks.json", elsewhere)
        write(self.a, ".brain/version.txt", "version: 9.9.9\n")
        sync.syncNow(self.a)
        with mock.patch.object(hooks, "background") as started:
            sync.syncNow(self.b)
            sync.syncNow(self.b)
        started.assert_called_once_with(self.b, "code")
        hooks.newCode(self.b)
        self.assertEqual(agents.outdated(self.b), [".agents/hooks.json"])
        self.assertEqual(read(self.b, ".agents/hooks.json"), elsewhere)
        self.assertEqual(json.loads(read(self.b, ".codex/hooks.json"))["mine"], 1)
        (self.b / ".codex/hooks.json").unlink()  # this machine has no Codex files: none are made
        hooks.newCode(self.b)
        self.assertFalse((self.b / ".codex/hooks.json").exists())


class TestWarningsAndRecovery(SyncCase):
    def testLongIntervalIsNotStale(self):
        cfg = sync.config(self.a)
        sync.saveConfig(self.a, {**cfg, "mode": "interval", "intervalMinutes": 360})
        sync.tick(self.a)
        sync.tick(self.b)
        in7h = time.time() + 7 * 3600  # one 6 h interval passed: fine
        self.assertEqual([w for w in sync.warnings(self.a, now=in7h) if w["kind"] == "self"], [])
        self.assertFalse(sync.machines(self.b, sync.config(self.b), now=in7h)[0]["stale"])
        in13h = time.time() + 13 * 3600  # two intervals: stale
        self.assertTrue(sync.machines(self.b, sync.config(self.b), now=in13h)[0]["stale"])

    def testManualWithDriveDoesNotWarnOld(self):
        cfg = sync.config(self.a)
        sync.saveConfig(self.a, {**cfg, "mode": "manual", "drive": "gdrive:brain"})
        self.assertEqual([w for w in sync.warnings(self.a) if w["kind"] == "drive"], [])
        sync.updateState(self.a, lastDrive={"time": "x", "stamp": time.time(), "ok": False})
        self.assertEqual(len([w for w in sync.warnings(self.a) if w["kind"] == "drive"]), 1)  # a failure still shows

    def testSessionStartPullIsNotAGoodTurn(self):
        sync.tick(self.b)
        before = sync.state(self.b)["lastSync"]
        write(self.a, "plans/x.md", "x\n")
        sync.tick(self.a)
        hooks.start(self.b)  # pulls, but a stopped service must still show after 4 h
        self.assertEqual(sync.state(self.b)["lastSync"], before)
        self.assertTrue((self.b / "plans/x.md").exists())

    def testLeftoverRebaseAndIndexLockAreRecovered(self):
        write(self.a, "memory/profile.md", "# Profile\nfrom pc\n")
        sync.tick(self.a)
        write(self.b, "memory/profile.md", "# Profile\nfrom server\n")
        sync.commitLocal(self.b, sync.config(self.b))
        sync.fetch(self.b, sync.config(self.b))
        (sync.home(self.b) / oldRebase.MARK).write_bytes(b"")  # the sync's own rebase ...
        out = subprocess.run(["git", "-C", str(self.b), "rebase", "origin/main"], capture_output=True, text=True)
        self.assertNotEqual(out.returncode, 0)  # ... stopped in a conflict, as if the machine went off right here
        self.assertTrue((self.b / ".git/rebase-merge").is_dir() or (self.b / ".git/rebase-apply").is_dir())
        lockFile = self.b / ".git/index.lock"
        lockFile.write_bytes(b"")
        old = time.time() - 3600
        os.utime(lockFile, (old, old))
        self.assertIn(sync.tick(self.b), ("ok", "pushed"))
        self.assertFalse(lockFile.exists())
        self.assertFalse((self.b / ".git/rebase-merge").exists())
        self.assertEqual(read(self.b, "memory/profile.md"), "# Profile\nfrom server\n")  # ours kept in place
        self.assertTrue(list((self.b / "memory").glob("profile.conflict-*.md")))  # theirs next to it

    def testUsersOwnRebaseIsNotAborted(self):
        write(self.a, "memory/profile.md", "# Profile\nfrom pc\n")
        sync.tick(self.a)
        write(self.b, "memory/profile.md", "# Profile\nfrom server\n")
        sync.commitLocal(self.b, sync.config(self.b))
        sync.fetch(self.b, sync.config(self.b))
        subprocess.run(["git", "-C", str(self.b), "rebase", "origin/main"], capture_output=True)  # the user, by hand
        sync.tick(self.b)
        self.assertTrue((self.b / ".git/rebase-merge").is_dir() or (self.b / ".git/rebase-apply").is_dir())
        git(self.b, "rebase", "--abort")

    def testEveryOldLockOfGitIsRemoved(self):
        """A git killed midway leaves its lock; each of these stopped the sync until somebody deleted the file."""
        write(self.a, "projects/x/x.md", "one\n")
        sync.syncNow(self.a)
        old = time.time() - 3600
        for i, name in enumerate(("brain/merge.index.lock", "brain/incoming.index.lock", "refs/heads/main.lock",
                                  "refs/remotes/origin/main.lock", "refs/brainTried/main.lock", "packed-refs.lock", "HEAD.lock")):
            with self.subTest(name):
                write(self.a, "projects/x/x.md", f"one\n{i}\n")
                self.assertEqual(sync.tick(self.a), "pushed")
                write(self.b, f"diary/n{i}.md", "x\n")
                lockFile = self.b / ".git" / name
                lockFile.parent.mkdir(parents=True, exist_ok=True)
                lockFile.write_bytes(b"")
                os.utime(lockFile, (old, old))
                self.assertEqual(sync.tick(self.b), "pushed")
                self.assertFalse(lockFile.exists())
                self.assertEqual(read(self.b, "projects/x/x.md"), f"one\n{i}\n")
        self.assertTrue((sync.home(self.b) / "sync.lock").exists())  # brain's own lock files stay (core/lock.py)

    def testFreshIndexLockIsLeftAlone(self):
        lockFile = self.a / ".git/index.lock"
        lockFile.write_bytes(b"")  # someone's git runs right now
        write(self.a, "notes/n.md", "n\n")
        self.assertTrue(sync.tick(self.a).startswith("error"))
        self.assertTrue(lockFile.exists())
        lockFile.unlink()
        self.assertEqual(sync.tick(self.a), "pushed")


class TestModes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        (self.brain / ".git").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def writeConfig(self, data: dict) -> None:
        sync.writeJson(sync.home(self.brain) / "config.json", data)

    def testDefaultIsLiveEveryMinute(self):
        cfg = sync.config(self.brain)
        self.assertEqual(cfg["mode"], "live")
        self.assertEqual(sync.turnSeconds(cfg), 60)
        self.assertEqual(sync.turnSeconds({**cfg, "mode": "interval"}), 15 * 60)

    def testBadValuesFallBack(self):
        for bad in [0, -5, "10", True, None]:
            self.writeConfig({"mode": "nonsense", "intervalMinutes": bad})
            cfg = sync.config(self.brain)
            self.assertEqual((cfg["mode"], cfg["intervalMinutes"]), ("live", 15), bad)


class FakeClock:
    """A clock for the service loop: sleep() moves it on, nothing really waits."""

    def __init__(self):
        self.now = 1000.0

    def time(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TestService(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name)
        (self.brain / ".git").mkdir()
        sync.saveConfig(self.brain, {**sync.config(self.brain), "enabled": True})
        self.clock = FakeClock()
        self.turns = []

    def tearDown(self):
        self.tmp.cleanup()

    def turn(self, brain):
        self.turns.append(self.clock.now)
        return "ok"

    def loop(self, turn=None, loops=5):
        return service.run(self.brain, clock=self.clock.time, sleep=self.clock.sleep, turn=turn or self.turn,
                           loops=loops, beat=False)

    def runFor(self, minutes, **cfg):
        if cfg:
            sync.saveConfig(self.brain, {**sync.config(self.brain), **cfg})
        return self.loop(loops=int(minutes * 60 / service.STEP))

    def gaps(self):
        return {round(b - a) for a, b in zip(self.turns, self.turns[1:])}

    def setOwner(self, pid, beat=None, hostName=None):
        sync.writeJson(sync.home(self.brain) / service.INFO_FILE,
                       {"pid": pid, "host": hostName or socket.gethostname(), "beat": beat or time.time()})

    def testLiveTurnsEveryMinuteFromTheStart(self):
        start = self.clock.now
        self.runFor(10)
        self.assertEqual(self.turns[0], start)  # the first turn at once (logon, restart)
        self.assertEqual(self.gaps(), {60})
        self.assertEqual(len(self.turns), 10)

    def testIntervalTurns(self):
        self.runFor(60, mode="interval", intervalMinutes=20)
        self.assertEqual(self.gaps(), {1200})
        self.assertEqual(len(self.turns), 3)

    def testManualOffOrRemovedLeave(self):
        for cfg in [{"mode": "manual"}, {"mode": "live", "enabled": False}, {"enabled": True, "service": False}]:
            sync.saveConfig(self.brain, {**sync.config(self.brain), **cfg})
            self.assertEqual(self.loop(), "not wanted", cfg)
        self.assertEqual(self.turns, [])

    def testShorterIntervalAppliesAtOnce(self):
        sync.saveConfig(self.brain, {**sync.config(self.brain), "mode": "interval", "intervalMinutes": 60})

        def turn(brain):
            self.turns.append(self.clock.now)
            if len(self.turns) == 1:  # right after the first turn the user picks live
                sync.saveConfig(brain, {**sync.config(brain), "mode": "live"})
            return "ok"
        self.loop(turn=turn, loops=40)
        self.assertEqual(self.gaps(), {60})  # not an hour later

    def testStopFileEndsTheLoopAfterTheTurn(self):
        stopFile = sync.home(self.brain) / service.STOP_FILE
        stopFile.write_bytes(b"")  # left over from an earlier stop: must not stop a new service

        def turn(brain):
            self.turns.append(self.clock.now)
            stopFile.write_bytes(b"")  # brain sync service off, while this one runs
            return "ok"
        self.assertEqual(self.loop(turn=turn, loops=50), "stopped")
        self.assertEqual(len(self.turns), 1)
        self.assertFalse(stopFile.exists())

    def testNewCodeRestarts(self):
        version = self.brain / ".brain" / "version.txt"
        version.parent.mkdir()
        version.write_text("version: 1\n")

        def turn(brain):
            self.turns.append(self.clock.now)
            version.write_text("version: 2\n")  # deploy, or a pull that brought new code
            return "ok"
        with mock.patch.object(service.host, "startService") as start, \
                mock.patch.dict(os.environ, {"BRAIN_NO_SERVICE": ""}):
            self.assertEqual(self.loop(turn=turn), "new code")
        self.assertEqual(start.called, not service.host.MANAGED)
        self.assertIsNone(service.info(self.brain)["pid"])  # the new one may claim the brain at once

    def testFailingTurnDoesNotEndTheService(self):
        def turn(brain):
            self.turns.append(self.clock.now)
            raise OSError("a note is open in another program")
        self.assertEqual(self.loop(turn=turn, loops=30), "loops done")
        self.assertEqual(len(self.turns), 3)  # still a turn every minute
        self.assertIn("OSError", service.info(self.brain)["lastTurnResult"])

    def testUnreadableInfoDoesNotEndTheService(self):
        real = sync.loadJson

        def flaky(path):
            return None if path.name == service.INFO_FILE and len(self.turns) == 1 else real(path)
        with mock.patch.object(sync, "loadJson", side_effect=flaky):
            self.assertEqual(self.loop(loops=30), "loops done")
        self.assertEqual(len(self.turns), 3)

    def testUnreadableStateIsNotOverwritten(self):
        sync.updateState(self.brain, lastDrive={"ok": True, "stamp": 5.0})
        with mock.patch.object(sync, "loadJson", return_value=None):
            sync.updateState(self.brain, lastSync=1.0)
        self.assertEqual(sync.state(self.brain)["lastDrive"], {"ok": True, "stamp": 5.0})

    def testStateOfManyAtOnce(self):
        """The page, a session's hook and the service write at the same time: nobody's news is lost."""
        def write(n: int) -> None:
            for i in range(12):
                sync.updateState(self.brain, conflicts=lambda old: [*(old or []), f"{n}-{i}"], **{f"key{n}": i})  # noqa: B023
        threads = [threading.Thread(target=write, args=(n,)) for n in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        st = sync.state(self.brain)
        self.assertEqual(len(st["conflicts"]), 60)
        self.assertEqual([st.get(f"key{n}") for n in range(5)], [11] * 5)

    def testOneServicePerBrain(self):
        self.setOwner(os.getppid())  # a live process, fresh beat
        self.assertTrue(service.running(self.brain))
        self.assertEqual(self.loop(), "already running")
        self.setOwner(os.getppid(), time.time() - service.BEAT_STALE - 1)  # pid alive but silent
        self.assertFalse(service.running(self.brain))
        self.setOwner(99999999)  # fresh beat, dead pid
        self.assertFalse(service.running(self.brain))

    def testWebInAContainerTrustsTheBeat(self):
        self.setOwner(99999999, hostName="theServerHost")  # pid of the host, page in a container with its own name
        self.assertTrue(service.running(self.brain))
        self.setOwner(99999999, time.time() - service.BEAT_STALE - 1, hostName="theServerHost")
        self.assertFalse(service.running(self.brain))

    def testReplacedServiceLeaves(self):
        def turn(brain):
            self.setOwner(os.getpid() + 1)  # another service claimed the brain meanwhile
            return "ok"
        self.assertEqual(self.loop(turn=turn), "replaced")

    def testHeartbeatDuringALongTurn(self):
        with mock.patch.object(service, "BEAT_EVERY", 0.05):
            def turn(brain):
                start = service.info(brain)["beat"]
                time.sleep(0.4)  # a slow push
                self.assertGreater(service.info(brain)["beat"], start)
                self.assertTrue(service.running(brain))
                return "ok"
            service.run(self.brain, clock=self.clock.time, sleep=self.clock.sleep, turn=turn, loops=1, beat=True)

    def testEnsureInstallsOldBrainsAndStartsDeadOnes(self):
        with mock.patch.object(service.host, "startService") as start, \
                mock.patch.object(service.host, "installService") as installed, \
                mock.patch.dict(os.environ, {"BRAIN_NO_SERVICE": ""}):
            self.assertIsNone(sync.config(self.brain)["service"])  # a 0.13 brain: never decided
            self.assertEqual(service.ensure(self.brain), "installed")
            self.assertTrue(sync.config(self.brain)["service"])
            self.assertEqual(installed.call_count, 1)
            self.assertEqual(service.ensure(self.brain), "started")
            self.setOwner(os.getppid())
            self.assertEqual(service.ensure(self.brain), "running")
            sync.updateState(self.brain, serviceRev=service.host.SERVICE_REV - 1)  # an older task / unit form
            self.assertEqual(service.ensure(self.brain), "installed")
            sync.saveConfig(self.brain, {**sync.config(self.brain), "mode": "manual"})
            self.assertEqual(service.ensure(self.brain), "off")
            sync.saveConfig(self.brain, {**sync.config(self.brain), "mode": "live", "service": False})
            self.assertEqual(service.ensure(self.brain), "off")  # removed by the user: stays removed
        self.assertEqual(installed.call_count, 2)

    def testEnsureReportsAFailedStart(self):
        sync.saveConfig(self.brain, {**sync.config(self.brain), "service": True})
        sync.updateState(self.brain, serviceRev=service.host.SERVICE_REV)
        with mock.patch.object(service.host, "startService", side_effect=OSError("no user bus")), \
                mock.patch.dict(os.environ, {"BRAIN_NO_SERVICE": ""}):
            self.assertTrue(service.ensure(self.brain).startswith("failed"))
        self.assertIn("no user bus", sync.state(self.brain)["lastError"]["message"])

    def testServiceWarning(self):
        sync.saveConfig(self.brain, {**sync.config(self.brain), "service": True})
        with mock.patch.dict(os.environ, {"BRAIN_NO_SERVICE": ""}):
            self.assertIn("service", [w["kind"] for w in sync.warnings(self.brain)])
            self.setOwner(os.getppid())
            self.assertNotIn("service", [w["kind"] for w in sync.warnings(self.brain)])

    def testHeartbeatSurvivesAFailedRead(self):
        real = sync.loadJson
        failures = {"n": 0}

        def flaky(path):
            if path.name == service.INFO_FILE and failures["n"] < 3:
                failures["n"] += 1
                return None
            return real(path)
        with mock.patch.object(service, "BEAT_EVERY", 0.05):
            def turn(brain):
                start = service.info(brain)["beat"]
                with mock.patch.object(sync, "loadJson", side_effect=flaky):
                    time.sleep(0.3)
                time.sleep(0.3)  # the beat thread is still alive after the failed reads
                self.assertGreater(service.info(brain)["beat"], start)
                return "ok"
            service.run(self.brain, clock=self.clock.time, sleep=self.clock.sleep, turn=turn, loops=1, beat=True)
        self.assertEqual(failures["n"], 3)

    def testBeatNeverWritesOverAnotherOwner(self):
        self.setOwner(4242)
        self.assertFalse(service.setInfo(self.brain, os.getpid(), beat=1.0))
        self.assertEqual(service.info(self.brain)["pid"], 4242)
        self.setOwner(None)
        self.assertTrue(service.setInfo(self.brain, os.getpid(), pid=os.getpid()))

    def testUnreadableVersionIsNotNewCode(self):
        version = self.brain / ".brain" / "version.txt"
        version.parent.mkdir()
        version.write_text("version: 1\n")
        with mock.patch.object(service, "version", side_effect=["version: 1\n", None, None, None, None, None]):
            self.assertEqual(self.loop(loops=5), "loops done")

    def testUnreadableConfigNeitherStopsNorIsOverwritten(self):
        sync.saveConfig(self.brain, {**sync.config(self.brain), "mode": "interval", "intervalMinutes": 7})
        real = sync.loadJson
        with mock.patch.object(sync, "loadJson", side_effect=lambda path: None if path.name == "config.json" else real(path)):
            with self.assertRaises(sync.ConfigUnreadable):
                sync.config(self.brain)
            self.assertEqual(self.loop(loops=5), "loops done")  # did not leave as "sync off"
        cfg = sync.config(self.brain)
        self.assertEqual((cfg["enabled"], cfg["mode"], cfg["intervalMinutes"]), (True, "interval", 7))

    def testRestartWaitsForALongTurnWithoutStoppingIt(self):
        sync.saveConfig(self.brain, {**sync.config(self.brain), "service": True})
        self.setOwner(os.getppid())  # a live service, in a long turn: it never leaves within the wait
        with mock.patch.dict(os.environ, {"BRAIN_NO_SERVICE": ""}), \
                mock.patch.object(service.host, "installService"), mock.patch.object(service.host, "MANAGED", False), \
                mock.patch.object(service.host, "startService") as start, mock.patch.object(service.time, "sleep"), \
                mock.patch.object(service.time, "monotonic", side_effect=[0, 0, 31, 31]):
            note = service.restart(self.brain)
        self.assertIn("restarts itself", note)
        self.assertFalse((sync.home(self.brain) / service.STOP_FILE).exists())  # so it takes the new code path
        start.assert_not_called()  # install(start=False): no second service next to the old one

    def testRestartOfAStoppedService(self):
        sync.saveConfig(self.brain, {**sync.config(self.brain), "service": True})
        with mock.patch.dict(os.environ, {"BRAIN_NO_SERVICE": ""}), \
                mock.patch.object(service.host, "installService"), mock.patch.object(service.host, "MANAGED", False), \
                mock.patch.object(service.host, "startService") as start:
            self.assertEqual(service.restart(self.brain), "brain sync service restarted")
        start.assert_called_once()

    def testTestsNeverInstall(self):
        self.assertFalse(service.allowed())
        self.assertIn("skipped", service.install(self.brain))


class TestSafetyUnits(unittest.TestCase):
    def testLinuxTimerUsesCalendar(self):
        from host import linux
        units = linux.unitTexts("brainSync-x", ["-I", "brain.py", "sync", "service", "run"], 4)
        timer, svc = units["brainSync-x.timer"], units["brainSync-x.service"]
        self.assertIn("OnCalendar=*-*-* 00/4:00:00", timer)  # wall clock: still fires after a timer restart
        self.assertIn("Persistent=true", timer)
        self.assertNotIn("OnUnitActiveSec", timer)  # the 2026-12-18 trap
        self.assertIn("Restart=on-failure", svc)
        self.assertIn('"service" "run"', svc)

    @unittest.skipUnless(os.name == "nt", "Windows task XML")
    def testWindowsTaskEveryFourHoursAndAtLogon(self):
        from host import windows
        xml = windows.taskXml(["-I", "C:/b/.brain/brain.py", "sync", "service", "ensure"], 4)
        self.assertIn("<Interval>PT4H</Interval>", xml)
        self.assertIn("<LogonTrigger>", xml)
        self.assertIn("service ensure", xml)


class TestDriveSchedule(unittest.TestCase):
    def at(self, day, hour, minute=0):
        return datetime(2026, 12, day, hour, minute).timestamp()

    def testDueFromFourEveryDay(self):
        done = {"stamp": self.at(20, 4, 1), "ok": True}
        self.assertFalse(drive.due(done, self.at(20, 23)))
        self.assertFalse(drive.due(done, self.at(21, 3, 59)))
        self.assertTrue(drive.due(done, self.at(21, 4)))
        self.assertTrue(drive.due({}, self.at(21, 4, 30)))  # never backed up

    def testLateBackupDoesNotMoveTheTime(self):
        late = {"stamp": self.at(20, 19), "ok": True}  # the machine was off at 04:00
        self.assertFalse(drive.due(late, self.at(21, 3)))
        self.assertTrue(drive.due(late, self.at(21, 4)))  # next day again at 04:00, not at 19:00

    def testFailureRetriedHourly(self):
        failed = {"stamp": self.at(21, 4), "ok": False}
        self.assertFalse(drive.due(failed, self.at(21, 4, 30)))
        self.assertTrue(drive.due(failed, self.at(21, 5)))
        retried = {"stamp": self.at(21, 9), "ok": True}
        self.assertFalse(drive.due(retried, self.at(21, 23)))
        self.assertTrue(drive.due(retried, self.at(22, 4)))

    def testDailyStartsOneBackgroundBackup(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp)
            (brain / ".git").mkdir()
            now = self.at(21, 4, 5)
            with mock.patch.object(hooks, "background") as bg:
                self.assertFalse(drive.daily(brain, now))  # no Drive remote set
                drive.setRemote(brain, "gdrive:brain")
                self.assertTrue(drive.daily(brain, now))
                self.assertFalse(drive.daily(brain, now + 60))  # running: not twice
            bg.assert_called_once_with(brain, "drive")


class TestDriveFailures(unittest.TestCase):
    def testFailureBeforeTheBackupIsRecorded(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(drive.programs, "which", return_value=None):
            brain = Path(tmp)
            (brain / ".git").mkdir()
            drive.setRemote(brain, "gdrive:brain")
            sync.updateState(brain, driveRunning=time.time())
            with self.assertRaises(drive.DriveError):
                drive.now(brain)
            last = sync.state(brain)["lastDrive"]
            self.assertFalse(last["ok"])
            self.assertIn("rclone is not installed", last["message"])
            self.assertIsNone(sync.state(brain)["driveRunning"])
            self.assertFalse(drive.due(last, time.time() + 60))  # retried an hour later, not every minute
            self.assertTrue(drive.due(last, time.time() + 3601))


class TestDriveFolder(unittest.TestCase):
    def testFirstBackupNeverGoesOverOtherFiles(self):
        """rclone sync makes the folder match the brain: a wrong one had its files moved away (0.24)."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(drive.programs, "which", return_value="rclone"):
            brain, calls = Path(tmp), []
            (brain / ".git").mkdir()
            there = {"gdrive:photos": '[{"Name": "a.jpg"}]', "gdrive:odd": "?", "gdrive:brain": '[{"Name": ".brain"}, {"Name": "notes"}]',
                     "gdrive:empty": "[]"}

            def rclone(what, *args, timeout):
                calls.append(what)
                if what == "sync":  # as rclone 1.76 says it with --backup-dir
                    return subprocess.CompletedProcess([], 0, "", "INFO  : a.md: Copied (new)\nINFO  : b.md: Moved into backup dir\n")
                found = there.get(args[-1])
                return subprocess.CompletedProcess([], 0 if found else 3, found or "", "" if found else "directory not found")
            with mock.patch.object(drive, "rclone", side_effect=rclone):
                for remote, why in (("gdrive:photos", "holds other files"), ("gdrive:odd", "cannot be read")):
                    drive.setRemote(brain, remote)
                    with self.assertRaisesRegex(drive.DriveError, why):
                        drive.now(brain)
                    self.assertFalse(sync.state(brain)["lastDrive"]["ok"])
                self.assertNotIn("sync", calls)
                for remote in ("gdrive:brain", "gdrive:empty", "gdrive:new"):
                    drive.setRemote(brain, remote)
                    self.assertTrue(drive.now(brain)["ok"])
                calls.clear()
                result = drive.now(brain)
                self.assertEqual((result["copied"], result["deleted"]), (1, 1))
                self.assertEqual(calls, ["sync"])  # looked at once


EXPIRED = ("2026/12/24 13:05:02 INFO  : notes/no such host.md: Copied (new)\n"
           "2026/12/24 13:05:03 CRITICAL: Failed to create file system for \"gdrive:brain\": couldn't find root directory ID: Get "
           "\"https://www.googleapis.com/drive/v3/files/root?alt=json&fields=id&prettyPrint=false&supportsAllDrives=true\": couldn't fetch token: "
           "invalid_grant: maybe token expired? - try refreshing with \"rclone config reconnect gdrive:\"\n")
FIX = "Google login expired, run `rclone config reconnect gdrive:`"


class TestDriveReason(SyncCase):
    """Why the backup failed is told on every machine, with the fix, and without names of notes."""

    def fail(self, stderr: str, remote: str = "gdrive:brain") -> str:
        drive.setRemote(self.b, remote)
        sync.updateState(self.b, driveFolder=remote)
        out = subprocess.CompletedProcess([], 1, "", stderr)
        with mock.patch.object(drive, "rclone", return_value=out), mock.patch.object(drive.programs, "which", return_value="rclone"), \
                self.assertRaises(drive.DriveError) as e:
            drive.now(self.b)
        return str(e.exception)

    def told(self, brain: Path) -> list[str]:
        return [w["text"].split(": ", 2)[2] for w in sync.warnings(brain) if w["kind"] == "drive"]

    def testExpiredLoginIsToldEverywhere(self):
        self.assertIn(FIX, self.fail(EXPIRED))
        when = sync.state(self.b)["lastDrive"]["time"]
        self.assertEqual([w["text"] for w in sync.warnings(self.b) if w["kind"] == "drive"], [f"brain sync: Drive backup on server failed {when}: {FIX}"])
        with mock.patch.object(drive, "daily"):
            sync.tick(self.b)
            sync.tick(self.a)
        self.assertEqual(self.told(self.a), [f"{FIX} there"])
        self.assertTrue(any(FIX in line for line in hooks.start(self.a)))  # session start
        self.assertIn(f"{FIX} there", [t.split(": ", 2)[2] for lv, t in doctor.check(self.a) if "Drive backup" in t])
        self.assertIn("invalid_grant", sync.state(self.b)["lastDrive"]["message"])  # the end of a long message is kept
        self.assertLessEqual(len(sync.state(self.b)["lastDrive"]["message"]), 310)
        web = next(w for w in sync.warnings(self.a) if w["kind"] == "drive")
        self.assertEqual((web["why"], web["remote"]), ("login", "gdrive:"))

    def testNoNameOfANoteInTheSharedStatus(self):
        self.fail("ERROR : private/Big client/offer.md: Failed to copy: googleapi: Error 418: odd, teapot\n")
        self.assertNotIn("client", str(sync.state(self.b)["lastDrive"]))
        with mock.patch.object(drive, "daily"):
            sync.tick(self.b)
            sync.tick(self.a)
        self.assertNotIn("offer", git(self.remote, "log", "--all", "--format=%B", "refs/brain/status/server"))
        self.assertEqual(self.told(self.a), ["see `brain sync drive status` there"])

    def testReasons(self):
        for said, why in (("dial tcp: lookup oauth2.googleapis.com: no such host", "offline"), ("couldn't fetch token: Post: net/http: TLS handshake timeout", "offline"),
                          ("googleapi: Error 403: The user's Drive storage quota has been exceeded., storageQuotaExceeded", "full"),
                          ("googleapi: Error 403: User Rate Limit Exceeded, userRateLimitExceeded", "limit"),
                          ('didn\'t find section in config file ("nope")', "remote"), ("odd", ""),
                          ("2026/12/24 13:05:02 INFO  : invalid_grant.md: Copied (new)\nodd", ""),
                          ("2026/12/24 13:05:02 ERROR : notes/invalid_grant.md: Failed to copy: open notes/loginTimeout.md: odd", ""),
                          ("2026/12/24 13:05:02 ERROR : notes/a.md: Failed to copy: googleapi: Error 403: storageQuotaExceeded", "full"),
                          ('2026/12/24 13:05:02 CRITICAL: Failed to create file system for "x:brain": didn\'t find section in config file ("x")', "remote"),
                          ("2026/12/24 13:05:02 ERROR : error listing: dial tcp: lookup www.googleapis.com: no such host", "offline")):
            self.assertEqual(drive.reason(said), why, said)
        self.assertIn('reconnect "my drive:"`', drive.explain("login", "my drive:brain"))
        for remote in ("x`; rm -rf /:", 5, None, "$(x):"):  # another machine's status is not trusted
            self.assertIn("reconnect gdrive:`", drive.explain("login", remote))
        self.assertEqual([drive.explain(x) for x in ("newWord", "", None, ["login"])], [""] * 4)

    def testStatusOfAnOlderBrain(self):
        """Up to 0.27 a machine did not say why."""
        sync.updateState(self.b, lastDrive={"time": "2026-12-24 13:05", "stamp": time.time(), "ok": False, "message": "odd"})
        drive.setRemote(self.b, "gdrive:brain")
        with mock.patch.object(drive, "daily"):
            sync.tick(self.b)
            sync.tick(self.a)
        self.assertEqual(self.told(self.a), ["see `brain sync drive status` there"])


class DriveCheck:
    """brain sync drive check; the copy is made by hand in self.copy()."""

    def look(self) -> tuple[int, str]:
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = syncCli.run(self.a, "drive", ["check"])
        return code, out.getvalue() + err.getvalue()

    def age(self) -> None:
        """Everything in the brain is an hour old; the backup was made after that."""
        old = time.time() - 3600
        for f in self.a.rglob("*"):
            os.utime(f, (old, old)) if f.is_file() else None

    def old(self):
        """The backup is said to be later than the day these files were made (Windows keeps that day)."""
        good = sync.state(self.a)["driveGood"]
        sync.updateState(self.a, driveGood={**good, "started": time.time() + 60})
        for rel in ("notes/a.md", "notes/new.md", "notes/loginTimeout invalid_grant.md"):  # written after it
            os.utime(self.a / rel, (time.time() + 120,) * 2)

    def wholeAndNotWhole(self):
        write(self.a, "notes/a.md", "a\n")
        write(self.a, "private/big client.md", "b\n")
        write(self.a, "notes/ç d.md", "c\n")
        with mock.patch.object(drive, "daily"):
            sync.tick(self.a)
        self.assertEqual(self.look()[0], 1)  # no backup yet
        self.backup()
        code, said = self.look()
        self.assertEqual((code, "is whole" in said, said.count("\n")), (0, True, 1), said)
        write(self.a, "notes/a.md", "a changed\n")  # work after the backup is no error
        write(self.a, "notes/new.md", "n\n")
        write(self.a, "notes/loginTimeout invalid_grant.md", "its name is no reason\n")
        (self.a / "notes/ç d.md").unlink()
        code, said = self.look()
        self.assertEqual((code, " changed here since" in said), (0, True), said)
        (self.there / "private/big client.md").write_bytes(b"bad\n")
        (self.there / "memory/profile.md").unlink()
        self.old()
        code, said = self.look()
        self.assertEqual((code, "NOT whole: 2 files" in said, "a file in private/" in said, "client" in said), (1, True, True, False), said)
        self.assertEqual((self.there / "private/big client.md").read_bytes(), b"bad\n")  # only looked


class TestDriveCheckParse(DriveCheck, SyncCase):
    """Without rclone: what it would print."""

    def setUp(self):
        super().setUp()
        self.there = Path(self.tmp.name) / "copy"
        drive.setRemote(self.a, "gdrive:brain")
        self.times = mock.patch.object(drive, "changedSince", side_effect=lambda p, start: not p.exists() or p.stat().st_mtime >= start)
        self.times.start()  # the real one also looks at the day a file was made: all files here are new
        self.addCleanup(self.times.stop)
        patch = mock.patch.object(drive, "rclone", side_effect=self.rclone)
        patch.start()
        self.addCleanup(patch.stop)

    def rclone(self, what, *args, timeout):
        self.assertEqual(what, "check")
        files = lambda root: {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*")  # noqa: E731
                              if p.is_file() and ".git/brain/" not in p.as_posix()}
        a, b = files(self.a), files(self.there)
        lines = [("=" if a.get(p) == b.get(p) else "+" if p not in b else "-" if p not in a else "*") + f" {p}" for p in sorted({*a, *b})]
        bad = sum(x[0] != "=" for x in lines)
        return subprocess.CompletedProcess([], bool(bad), "\n".join(lines), f"NOTICE: {bad} differences found\n")

    def backup(self):
        self.age()
        shutil.copytree(self.a, self.there)
        now = time.time() - 60
        sync.updateState(self.a, driveGood={"started": now, "time": "2026-12-24 04:00", "remote": "gdrive:brain"})

    def testWholeAndNotWhole(self):
        self.wholeAndNotWhole()

    def testMovedNoteKeepsItsDate(self):
        write(self.a, "notes/a.md", "a\n")
        with mock.patch.object(drive, "daily"):
            sync.tick(self.a)
        self.backup()
        sync.updateState(self.a, driveGood={"started": time.time(), "time": "2026-12-24 04:00", "remote": "gdrive:brain"})
        (self.a / "notes/a.md").rename(self.a / "notes/b.md")
        self.assertEqual(self.look()[0], 0)  # not committed yet
        time.sleep(1.1)  # git's times are whole seconds
        with mock.patch.object(drive, "daily"):
            sync.tick(self.a)
        self.assertEqual(self.look()[0], 0)

    def testFailedCheckSaysWhy(self):
        self.there.mkdir()
        sync.updateState(self.a, driveGood={"started": time.time(), "time": "x", "remote": "gdrive:brain"})
        with mock.patch.object(drive, "rclone", return_value=subprocess.CompletedProcess([], 1, "", EXPIRED)):
            code, said = self.look()
        self.assertEqual((code, FIX in said), (1, True), said)


@unittest.skipUnless(shutil.which("rclone"), "no rclone")
class TestDriveCheckRclone(DriveCheck, SyncCase):
    """The real rclone with a folder of this computer as the remote."""

    def setUp(self):
        super().setUp()
        disk = Path(self.tmp.name) / "disk"
        disk.mkdir()
        self.there = disk / "brain"
        env = mock.patch.dict(os.environ, {"RCLONE_CONFIG": str(disk / "none.conf"), "RCLONE_CONFIG_DISK_TYPE": "alias", "RCLONE_CONFIG_DISK_REMOTE": str(disk)})
        env.start()
        self.addCleanup(env.stop)
        drive.setRemote(self.a, "disk:brain")

    def backup(self):
        self.age()
        drive.now(self.a)

    def testWholeAndNotWhole(self):
        self.wholeAndNotWhole()


class TestLinuxHost(unittest.TestCase):
    def testStartFailureIsAnError(self):
        from host import linux
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp}):
            unit = Path(tmp) / "systemd" / "user" / "brainSync-x.service"
            unit.parent.mkdir(parents=True)
            unit.write_text("x")
            failed = subprocess.CompletedProcess([], 1, "", "Failed to connect to bus")
            with mock.patch.object(linux, "systemctl", return_value=failed):
                with self.assertRaisesRegex(OSError, "Failed to connect to bus"):
                    linux.startService("brainSync-x", ["run"])

    def testUnitsRestartOnlyOnFailureAndFinishTheTurn(self):
        from host import linux
        with mock.patch.dict(os.environ, {"PATH": "/home/u/.local/bin:/usr/bin"}):
            svc = linux.unitTexts("brainSync-x", ["-I", "/home/u/50%/brain.py", "sync", "service", "run"], 4)["brainSync-x.service"]
        self.assertIn("Restart=on-failure", svc)  # a normal leave (sync off, manual) is not restarted forever
        self.assertIn("KillMode=mixed", svc)  # SIGTERM to the service only: its git step finishes
        self.assertIn('Environment="PATH=/home/u/.local/bin:/usr/bin"', svc)
        self.assertIn('"/home/u/50%%/brain.py"', svc)  # systemd would expand a bare %
        self.assertEqual(service.NEW_CODE, 75)


class TestDriveAndCli(unittest.TestCase):
    def testRemoteMustNameAFolder(self):
        for bad in ["gdrive:", "gdrive:/", "nocolon", ":x"]:
            with self.assertRaises(drive.DriveError, msg=bad):
                drive.checkRemote(bad)
        self.assertEqual(drive.checkRemote(" gdrive:brain "), "gdrive:brain")
        self.assertRegex(drive.oldDir("gdrive:brain"), r"^gdrive:brainOld/\d{4}-\d{2}-\d{2}-\d{4}$")

    def testNoRcloneIsAClearError(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(drive.programs, "which", return_value=None):
            brain = Path(tmp)
            (brain / ".git").mkdir()
            drive.setRemote(brain, "gdrive:brain")
            with self.assertRaisesRegex(drive.DriveError, "rclone is not installed"):
                drive.test(brain)

    def testTaskNameIsStableAndShort(self):
        self.assertEqual(syncCli.taskName(Path("C:/x/brain")), syncCli.taskName(Path("C:/x/brain")))
        self.assertRegex(syncCli.taskName(Path("C:/x/brain")), r"^brainSync-[0-9a-f]{8}$")

    def testStatusOfAPlainBrain(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = helpers.run("sync", "status", "--brain", tmp)
            self.assertIn("is not a brain", out.stderr)


if __name__ == "__main__":
    unittest.main()


class TestRealHooks(unittest.TestCase):
    """Deployed brains, hooks run as the agents run them (subprocess, stdin JSON); the end push is really detached."""

    def testStartPullsStopCommitsEndPushes(self):
        import os
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote, a, b = root / "remote.git", root / "pc", root / "server"
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
            ready.brain(a)
            out = subprocess.run([sys.executable, str(a / ".brain/brain.py"), "sync", "init", str(remote)],
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            mode = subprocess.run(["git", "-C", str(a), "ls-files", "-s", ".brain/brain"], capture_output=True, text=True)
            self.assertTrue(mode.stdout.startswith("100755"), mode.stdout)  # runnable on Linux even when pushed from Windows
            subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "-q", str(remote), str(b)], check=True)
            self.assertFalse((b / ".claude/settings.json").exists())  # machine-local: not in the repo
            out = subprocess.run([sys.executable, str(b / ".brain/brain.py"), "setup"], capture_output=True, text=True)
            self.assertIn(".claude/settings.json", out.stdout)
            subprocess.run([sys.executable, str(b / ".brain/brain.py"), "sync", "on"], check=True, capture_output=True)
            cfg = sync.config(b)
            cfg["machine"] = "server"
            sync.saveConfig(b, cfg)
            write(a, "projects/fromPc.md", "# from pc\n")
            subprocess.run([sys.executable, str(a / ".brain/brain.py"), "sync"], check=True, capture_output=True)
            env = {**os.environ, "BRAIN_HOOK_RAISE": "1"}
            env.pop("BRAIN_NO_BACKGROUND", None)

            def hook(script, *args):
                return subprocess.run([sys.executable, "-I", str(b / ".brain/hooks" / script), *args],
                                      input='{"session_id": "s1", "source": "startup"}', capture_output=True,
                                      text=True, encoding="utf-8", env=env)
            start = hook("sessionStart.py")
            self.assertEqual(start.returncode, 0, start.stderr)
            self.assertTrue((b / "projects/fromPc.md").is_file())
            self.assertIn("brain sync: took 1 newer", start.stdout)
            write(b, "inbox/fromServer.md", "# from server\n")
            self.assertEqual(hook("stop.py").returncode, 0)
            self.assertEqual(sync.ahead(b), 1)  # committed locally; the service's turn or the session end pushes it
            self.assertEqual(hook("sessionEnd.py").returncode, 0)
            for _ in range(100):  # the push runs detached
                if "inbox/fromServer.md" in git(remote, "ls-tree", "-r", "--name-only", "main"):
                    break
                time.sleep(0.3)
            self.assertIn("inbox/fromServer.md", git(remote, "ls-tree", "-r", "--name-only", "main"))
            for _ in range(50):  # let the detached process finish before the folder goes
                if not (b / ".git/brain/sync.lock").exists():
                    break
                time.sleep(0.2)
            time.sleep(1)


class TestRealService(unittest.TestCase):
    """The service as a real process on a deployed brain: first turn at once, seen as running, leaves on stop."""

    def testServiceProcessTurnsAndStops(self):
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote, a = root / "remote.git", root / "pc"
            subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
            ready.brain(a)
            out = subprocess.run([sys.executable, str(a / ".brain/brain.py"), "sync", "init", str(remote)],
                                 capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("service: skipped", out.stdout)  # tests never install a real task
            write(a, "inbox/beforeStart.md", "x\n")
            proc = subprocess.Popen([sys.executable, "-I", str(a / ".brain/brain.py"), "sync", "service", "run",
                                     "--brain", str(a)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            try:
                for _ in range(100):
                    if "inbox/beforeStart.md" in git(remote, "ls-tree", "-r", "--name-only", "main"):
                        break
                    time.sleep(0.2)
                self.assertIn("inbox/beforeStart.md", git(remote, "ls-tree", "-r", "--name-only", "main"))
                self.assertTrue(service.running(a))
                self.assertEqual(service.info(a)["pid"], proc.pid)
                status = subprocess.run([sys.executable, str(a / ".brain/brain.py"), "sync", "status"],
                                        capture_output=True, text=True)
                self.assertIn("service: running", status.stdout)
                self.assertTrue(service.stop(a))
                _, err = proc.communicate(timeout=20)
                self.assertEqual(proc.returncode, 0, err)
            finally:
                if proc.poll() is None:
                    proc.kill()
                proc.communicate()
