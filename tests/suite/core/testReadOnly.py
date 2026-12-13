"""6.1 read-only commands change no file (bytes and mtimes) of the brain."""

import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from tests.helpers import ROOT, run


def snapshot(folder: Path) -> dict:
    out = {}
    for p in sorted(folder.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(folder))] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
        else:
            out[str(p.relative_to(folder)) + "/"] = None
    return out


class TestReadOnlyCommands(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.brain = Path(cls.tmp.name) / "brain"
        cls.data = Path(cls.tmp.name) / "data"
        run("init", str(cls.brain), data=str(cls.data))
        card = "## 2026-11-01 10:00 · old topic · abcd1234\n- did x\n**Open:** call bank\n\n"
        (cls.brain / "memory" / "lastSession.md").write_text("# Last Sessions\n\n" + card, encoding="utf-8")
        (cls.brain / "trash" / "2026-12-01_1000").mkdir(parents=True)
        (cls.brain / "trash" / "2026-12-01_1000" / "a.md").write_text("a", encoding="utf-8")
        (cls.brain / "daily").mkdir()  # old layout, so migrate --preview has something to plan
        (cls.brain / "daily" / "2026-11-01.md").write_text("old", encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def check(self, *args, cwd=None):
        before = snapshot(self.brain)
        for _ in range(2):  # twice: the second run must not change a byte either
            run(*args, data=str(self.data))
            self.assertEqual(snapshot(self.brain), before, args)

    def testReadOnlyCommands(self):
        b = str(self.brain)
        for args in (["doctor", "--brain", b], ["doctor", "--json", "--brain", b],
                     ["doctor", "--tokenReport", "--brain", b], ["doctor", "--all", "--brain", b],
                     ["cards", "--preview", "--brain", b], ["migrate", "--preview", "--brain", b],
                     ["restore", "--brain", b], ["links"],
                     ["update", "--check", "--source", str(ROOT), "--brain", b],
                     ["deploy", "--check", b]):
            with self.subTest(args=args):
                self.check(*args)


if __name__ == "__main__":
    unittest.main()
