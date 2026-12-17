"""brain sync: two machines (two clones) and a bare repo as the remote; real git, real concurrent writers."""

import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
from tests import helpers  # noqa: F401

from sync import drive, hooks, sync  # noqa: E402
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
        write(self.a, "diary/2026-12-16.md", "# 2026-12-16\n")
        write(self.a, ".claude/settings.json", "{}\n")  # machine-local: never synced
        self.setMachine(self.a, "pc")
        sync.init(self.a, str(self.remote))
        self.b = root / "server"
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.b)], check=True)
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
        self.assertIn("diary/** merge=union", read(self.a, ".gitattributes"))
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


class TestMerges(SyncCase):
    def testAppendsOnBothSidesKeepBothLines(self):
        hooks.start(self.b)
        write(self.a, "diary/2026-12-16.md", "# 2026-12-16\n- pc line\n")
        write(self.b, "diary/2026-12-16.md", "# 2026-12-16\n- server line\n")
        sync.syncNow(self.a)
        r = sync.syncNow(self.b)
        self.assertEqual(r["conflicts"], [])
        text = read(self.b, "diary/2026-12-16.md")
        self.assertIn("- pc line", text)
        self.assertIn("- server line", text)
        sync.syncNow(self.a)
        self.assertEqual(read(self.a, "diary/2026-12-16.md"), text)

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


class TestPresenceAndTick(SyncCase):
    def testOtherMachineSeenActiveThenStale(self):
        sync.markActivity(self.a)
        sync.setPresence(self.a, sync.config(self.a), True)
        cfg = sync.config(self.b)
        sync.fetch(self.b, cfg)
        others = sync.otherActive(self.b, cfg)
        self.assertEqual([o["machine"] for o in others], ["pc"])
        later = time.time() + sync.PRESENCE_STALE + 60
        self.assertFalse(any(p["active"] for p in sync.presences(self.b, cfg, now=later)))

    def testPresenceCarriesDriveStatus(self):
        cfg = sync.config(self.a)
        sync.setPresence(self.a, cfg, False)
        sync.fetch(self.b, sync.config(self.b))
        self.assertNotIn("drive", sync.presences(self.b, sync.config(self.b))[0])
        sync.saveConfig(self.a, {**cfg, "drive": "gdrive:brain"})
        sync.updateState(self.a, lastDrive={"time": "2026-12-18 03:00", "stamp": 5.0, "ok": True})
        sync.setPresence(self.a, sync.config(self.a), False)
        self.assertEqual(sync.state(self.a)["presenceDrive"], 5.0)
        sync.fetch(self.b, sync.config(self.b))
        self.assertEqual(sync.presences(self.b, sync.config(self.b))[0]["drive"], {"time": "2026-12-18 03:00", "ok": True})

    def testPresenceIsOutsideMainHistory(self):
        before = self.remoteLog()
        sync.setPresence(self.a, sync.config(self.a), True)
        self.assertEqual(self.remoteLog(), before)

    def testTickPushesOnlyWhenIdle(self):
        write(self.a, "plans/t.md", "x\n")
        sync.markActivity(self.a)
        hooks.turnEnd(self.a)
        self.assertEqual(sync.tick(self.a), "ok")
        self.assertEqual(sync.ahead(self.a), 1)  # active session, nobody else: waits
        self.assertEqual(sync.tick(self.a, now=time.time() + 61 * 60), "pushed")
        self.assertEqual(sync.ahead(self.a), 0)

    def testTickPushesAtOnceWhenOtherIsActive(self):
        sync.markActivity(self.b)
        sync.setPresence(self.b, sync.config(self.b), True)
        write(self.a, "plans/t.md", "x\n")
        sync.markActivity(self.a)
        hooks.turnEnd(self.a)
        self.assertEqual(sync.tick(self.a), "pushed")

    def testWebWritePushesAtNextTick(self):
        write(self.b, "inbox/phone.md", "from phone\n")
        sync.markActivity(self.b)
        sync.updateState(self.b, pushSoon=True)
        self.assertEqual(sync.tick(self.b), "pushed")

    def testSessionEndPushes(self):
        write(self.a, "plans/e.md", "x\n")
        hooks.turnEnd(self.a)
        hooks.end(self.a)
        self.assertEqual(sync.ahead(self.a), 0)
        self.assertIn("plans/e.md", git(self.remote, "ls-tree", "-r", "--name-only", "main"))

    def testLiveModePushesEveryAnswer(self):
        cfg = sync.config(self.a)
        cfg["mode"] = "live"
        sync.saveConfig(self.a, cfg)
        write(self.a, "plans/l.md", "x\n")
        hooks.turnEnd(self.a)
        self.assertEqual(sync.ahead(self.a), 0)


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
            subprocess.run(["git", "clone", "-q", str(remote), str(b)], check=True)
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
            self.assertEqual(sync.ahead(b), 1)  # committed locally, not pushed (auto, no one else active)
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
