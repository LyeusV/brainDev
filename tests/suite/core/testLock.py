"""core/lock.py: one owner at a time, also with many waiters; free at once when the owner is killed."""

import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import RUNTIME
from core import lock

HOLD = ("import sys, time; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from core import lock\n"
        "with lock.heldPath(Path(sys.argv[2]), 0):\n    print('held', flush=True); time.sleep(60)")
COUNT = ("import sys; sys.path.insert(0, sys.argv[1]); from pathlib import Path; from core import lock\n"
         "f = Path(sys.argv[3])\nfor _ in range(25):\n    with lock.heldPath(Path(sys.argv[2]), 60):\n"
         "        n = int(f.read_text()); f.write_text(str(n + 1))")


class TestLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "sync.lock"

    def tearDown(self):
        self.tmp.cleanup()

    def free(self) -> bool:
        try:
            with lock.heldPath(self.path, 0):
                return True
        except lock.Busy:
            return False

    def testOneOwnerAlsoInTheSameProcess(self):
        with lock.heldPath(self.path, 0):
            self.assertFalse(self.free())
            self.assertIn(str(lock.os.getpid()), self.path.read_text())  # who holds it can be read
        self.assertTrue(self.free())

    def testAFileThatComesButCannotBeOpened(self):
        """It was not there at the first look: the wait still ends."""
        there = iter([False])
        with mock.patch.object(lock, "openFile", return_value=None), mock.patch.object(lock.os.path, "lexists", lambda _: next(there, True)):
            t = threading.Thread(target=lambda: self.assertRaises(lock.Busy, lock.acquire, self.path, 0.2), daemon=True)
            t.start()
            t.join(5)
            self.assertFalse(t.is_alive())

    def testAKilledOwnerFreesItAtOnce(self):
        p = subprocess.Popen([sys.executable, "-c", HOLD, str(RUNTIME), str(self.path)], stdout=subprocess.PIPE)
        self.addCleanup(p.stdout.close)
        self.assertEqual(p.stdout.readline().strip(), b"held")
        self.assertFalse(self.free())  # however long it takes: a slow owner keeps it
        p.kill()
        p.wait()
        with lock.heldPath(self.path, 2):
            pass

    def testManyProcessesNeverHoldItTogether(self):
        count = Path(self.tmp.name) / "count"
        count.write_text("0")
        ps = [subprocess.Popen([sys.executable, "-c", COUNT, str(RUNTIME), str(self.path), str(count)]) for _ in range(5)]
        self.assertEqual([p.wait(90) for p in ps], [0] * 5)
        self.assertEqual(count.read_text(), "125")

    def testWaitsForAShortOwner(self):
        fd = lock.acquire(self.path, 0)
        threading.Timer(0.2, lock.release, [fd]).start()
        start = time.monotonic()
        with lock.heldPath(self.path, 5):
            self.assertLess(time.monotonic() - start, 3)

    def testAProgramThatMayNotMakeTheFile(self):
        """Codex's sandbox: `brain task add` said "another program is writing" for ever. A file that is not there is held by nobody."""
        real, path = os.open, Path(self.tmp.name) / "none" / "tasks.lock"

        def refuse(p, *args, **kw):
            if Path(p) == path:
                raise PermissionError(13, "Access is denied") if args[0] & os.O_CREAT else FileNotFoundError(p)
            return real(p, *args, **kw)
        start = time.monotonic()
        with mock.patch.object(lock.os, "open", refuse), lock.heldPath(path):
            self.assertLess(time.monotonic() - start, 1.5)
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError(13, "Access is denied")), lock.heldPath(path.parent / "no" / "x.lock"):
            pass

    def testARefusalOnceDoesNotWaitForEver(self):
        real, calls = lock.openFile, []
        with lock.heldPath(self.path, 0), mock.patch.object(lock, "openFile", lambda p: calls.append(1) or (None if len(calls) == 1 else real(p))), \
                mock.patch.object(lock.os.path, "lexists", return_value=False):
            with self.assertRaises(lock.Busy):
                lock.acquire(self.path, 0.2)

    def testALeftoverFileOfAnOldVersionIsNoLock(self):
        self.path.write_text("1234 1 someHost\n")
        self.assertTrue(self.free())

    def testASyncedBrainKeepsItsLocksInItsOwnGitFolder(self):
        brain = Path(self.tmp.name) / "brain"
        self.assertEqual(lock.lockPath(brain, "cards").parent, lock.paths.DATA_DIR / "locks")
        (brain / ".git" / "brain").mkdir(parents=True)
        self.assertEqual(lock.lockPath(brain, "cards"), brain / ".git" / "brain" / "locks" / "cards.lock")


if __name__ == "__main__":
    unittest.main()
