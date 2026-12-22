"""core/lock.py: a lock whose owner is gone (reboot, killed process) is broken at once, not after STALE."""

import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import tests.helpers  # noqa: F401 (puts runtime/ on the path)
from core import lock


class TestLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "sync.lock"

    def tearDown(self):
        self.tmp.cleanup()

    def deadPid(self) -> int:
        p = subprocess.Popen([sys.executable, "-c", "pass"])
        p.wait()
        return p.pid

    def write(self, text: str) -> None:
        self.path.write_text(text + "\n", encoding="utf-8")

    def testWritesHost(self):
        with lock.heldPath(self.path, 0, 900):
            parts = self.path.read_text(encoding="utf-8").split()
        self.assertEqual((int(parts[0]), parts[2]), (os.getpid(), socket.gethostname()))
        self.assertFalse(self.path.exists())

    def testDeadPidBrokenAtOnce(self):
        self.write(f"{self.deadPid()} {time.time():.0f} {socket.gethostname()}")
        with lock.heldPath(self.path, 0, 900):
            pass

    def testBeforeBootBrokenAtOnce(self):
        boot = lock.bootTime()
        self.assertIsNotNone(boot)
        self.write(f"{os.getppid()} {boot - 60:.0f} {socket.gethostname()}")  # pid alive, but from before the boot
        with lock.heldPath(self.path, 0, 900):
            pass

    def testLiveOwnerHolds(self):
        self.write(f"{os.getppid()} {time.time():.0f} {socket.gethostname()}")
        with self.assertRaises(lock.Busy):
            with lock.heldPath(self.path, 0, 900):
                pass

    def testOtherHostOrOldFormatWaitsForStale(self):
        for text in (f"{self.deadPid()} {time.time():.0f} someContainer", f"{self.deadPid()} {time.time():.0f}"):
            self.write(text)
            with self.assertRaises(lock.Busy):
                with lock.heldPath(self.path, 0, 900):
                    pass
            old = time.time() - 1000
            os.utime(self.path, (old, old))
            with lock.heldPath(self.path, 0, 900):
                pass

    def testOwnerGone(self):
        me = socket.gethostname()
        self.assertTrue(lock.ownerGone(f"{os.getpid()} 100 {me}", boot=1000))
        self.assertFalse(lock.ownerGone(f"{os.getpid()} 2000 {me}", boot=1000))
        self.assertFalse(lock.ownerGone("garbage"))
        self.assertFalse(lock.ownerGone(f"x y {me}"))
        self.assertTrue(lock.pidAlive(os.getpid()))
        self.assertFalse(lock.pidAlive(self.deadPid()))

    def testReleaseWhileAWaiterReadsTheFile(self):  # Windows refuses the delete then: the lock stayed for a minute
        with lock.heldPath(self.path):
            reader = open(self.path, encoding="utf-8")
            threading.Timer(0.15, reader.close).start()
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
