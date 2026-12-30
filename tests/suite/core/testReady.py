"""tests/ready.py: what the tests copy is what the real commands make."""

import re
import tempfile
import unittest
from pathlib import Path

from tests import helpers, ready
from tests.suite.sync import testSync


def files(root: Path) -> dict:
    return {p.relative_to(root).as_posix(): p.read_bytes() if p.is_file() else None for p in root.rglob("*") if "__pycache__" not in p.parts}


class TestReady(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def testABrainIsWhatInitMakes(self):
        real, copied = self.root / "real" / "brain", self.root / "copy" / "brain"
        self.assertEqual(helpers.run("init", str(real)).returncode, 0)
        ready.brain(copied)
        a, b = files(real), files(copied)
        self.assertEqual(sorted(a), sorted(b))
        self.assertGreater(len(a), 100)
        for name in a:
            data = a[name]
            for old, new in zip(ready.ways(real), ready.ways(copied)):
                data = data and data.replace(old, new)
            if name == ".brain/version.txt":  # the minute it was made in
                data, b[name] = (re.sub(rb"deployed: .*", b"", x) for x in (data, b[name]))
            self.assertEqual(data, b[name], name)

    def testTwoMachinesAreConnectedToTheirOwnRemote(self):
        root = self.root / "own"
        made = ready.copy(ready.first("twoMachines", testSync.twoMachines), root)
        for brain in ("pc", "server"):
            self.assertEqual(Path(testSync.git(root / brain, "remote", "get-url", "origin")), root / "remote.git")
            self.assertEqual(testSync.git(root / brain, "status", "--porcelain"), "")
            self.assertEqual(testSync.git(root / brain, "rev-parse", "HEAD"), testSync.git(root / "remote.git", "rev-parse", "main"))
        name = Path(made["place"]).name
        self.assertEqual([k for k, v in files(root).items() if v and re.search(re.escape(name).encode(), v)], [])


if __name__ == "__main__":
    unittest.main()
