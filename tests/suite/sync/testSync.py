"""brain sync: two machines (two clones) and a bare repo as the remote; real git, real concurrent writers."""

import json
import os
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock
from tests import helpers  # noqa: F401

from clients import agents  # noqa: E402
from sync import drive, hooks, oldRebase, service, sync  # noqa: E402
from sync import cli as syncCli  # noqa: E402
from doctor import doctor  # noqa: E402


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True).stdout.strip()


def write(brain: Path, rel: str, text: str) -> None:
    p = brain / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode("utf-8"))


def read(brain: Path, rel: str) -> str:
    return (brain / rel).read_bytes().decode("utf-8")


class SyncCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.remote = root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.remote)], check=True)
        self.a = root / "pc"
        self.a.mkdir()
        write(self.a, "AGENTS.md", "# brain\n")
        write(self.a, "memory/profile.md", "# Profile\nname: test\n")
        write(self.a, "diary/diary-2026-12-16.md", "# 2026-12-16\n")
        write(self.a, ".claude/settings.json", "{}\n")  # machine-local: never synced
        self.setMachine(self.a, "pc")
        sync.init(self.a, str(self.remote))
        self.b = root / "server"
        subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "-q", str(self.remote), str(self.b)], check=True)
        self.setMachine(self.b, "server")
        sync.turnOn(self.b)
        self.detach = mock.patch.object(hooks, "background", side_effect=lambda brain, what: hooks.runBackground(brain, what))
        self.detach.start()

    def tearDown(self):
        self.detach.stop()
        self.tmp.cleanup()

    def setMachine(self, brain: Path, name: str) -> None:
        cfg = sync.config(brain)
        cfg["machine"] = name
        sync.saveConfig(brain, cfg)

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
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(drive.shutil, "which", return_value=None):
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
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(drive.shutil, "which", return_value="rclone"):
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
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(drive.shutil, "which", return_value=None):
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
            self.assertEqual(helpers.run("init", str(a)).returncode, 0)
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
            self.assertEqual(helpers.run("init", str(a)).returncode, 0)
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
