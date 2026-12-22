"""tools/updateCheck.py: an update must leave exactly what a new install makes; and brains from before the first release."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import ROOT, run

sys.path.insert(0, str(ROOT / "tools"))
import updateCheck  # noqa: E402

from install import manifest  # noqa: E402


@unittest.skipUnless((ROOT / "tools").is_dir(), "a deployed copy")
class TestUpdateCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.old = self.root / "old"
        for part in updateCheck.PARTS:
            src = ROOT / part
            if src.is_dir():
                shutil.copytree(src, self.old / part, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy(src, self.old / part)

    def tearDown(self):
        self.tmp.cleanup()

    def testFilesOfTheOldVersionGo(self):
        (self.old / "runtime" / "gone").mkdir()
        (self.old / "runtime" / "gone" / "old.py").write_text("x = 1\n", encoding="utf-8")
        (self.old / "skills" / "brain-old").mkdir()
        (self.old / "skills" / "brain-old" / "SKILL.md").write_text("old\n", encoding="utf-8")
        (self.old / "runtime" / "web" / "static" / "assets" / "index-old.js").write_text("old\n", encoding="utf-8")
        (self.old / "template" / "AGENTS.md").write_text("# old rules\n", encoding="utf-8")
        (self.old / "template" / "templates" / "oldThing.md").write_text("old\n", encoding="utf-8")
        (self.old / "template" / "templates" / "task.md").write_text("old\n", encoding="utf-8")
        (self.old / "template" / "templates" / "person.md").unlink()
        self.assertEqual(updateCheck.compare(self.old, ROOT, self.root), [])

    def testJunkIsFound(self):  # a new top file the update does not know how to remove
        (self.old / "template" / "oldThing.md").write_text("old\n", encoding="utf-8")
        self.assertEqual(updateCheck.compare(self.old, ROOT, self.root), ["left behind by the update: oldThing.md"])

    def testBrainFromBeforeTheFirstReleaseIsRefused(self):
        target = self.root / "brain"
        self.assertEqual(run("init", str(target), data=str(self.root / "data")).returncode, 0)
        meta = manifest.path(target)
        data = json.loads(meta.read_text(encoding="utf-8"))
        data["format"] = manifest.FORMAT - 1
        meta.write_text(json.dumps(data), encoding="utf-8")
        r = run("deploy", str(target), data=str(self.root / "data"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("brain delete", r.stderr)


if __name__ == "__main__":
    unittest.main()
