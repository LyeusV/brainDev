"""brain delete (install/remove.py): nothing without the typed name, nothing left after it, other brains untouched."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import BRAIN, run  # noqa: F401

SCRIPT = "import sys; from pathlib import Path; from install import remove; print(remove.delete(Path(sys.argv[1])))"


class TestRemove(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.data = self.root / "data"
        self.brain = self.root / "myBrain"
        self.project = self.root / "shop"
        (self.project / ".claude").mkdir(parents=True)
        (self.project / ".claude" / "settings.local.json").write_text('{"model": "x"}', encoding="utf-8")
        self.brainRun("init", str(self.brain))
        self.brainRun("deploy", str(self.brain))
        self.brainRun("link", str(self.project), "--brain", str(self.brain))

    def tearDown(self):
        self.tmp.cleanup()

    def env(self):
        return {**os.environ, "LOCALAPPDATA": str(self.data), "APPDATA": str(self.root / "roaming"), "BRAIN_NO_SERVICE": "1", "BRAIN_NO_BACKGROUND": "1"}

    def brainRun(self, *args, **kw):
        return subprocess.run([sys.executable, str(BRAIN), *args], env=self.env(), capture_output=True, text=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL, **kw)

    def delete(self, brain):
        return subprocess.run([sys.executable, "-c", SCRIPT, str(brain)], cwd=brain, capture_output=True, text=True, encoding="utf-8",
                              env={**self.env(), "PYTHONPATH": str(BRAIN.parent)})

    def testOnlyListsWithoutATerminal(self):
        r = self.brainRun("delete", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 1)
        self.assertIn("nothing deleted", r.stderr)
        self.assertIn(str(self.project), r.stdout)
        self.assertTrue((self.brain / "AGENTS.md").is_file())

    def testNothingLeft(self):
        (self.brain / "notes" / "a.md").write_text("x", encoding="utf-8")
        subprocess.run(["git", "init", "-q", str(self.brain)], check=True)
        subprocess.run(["git", "-C", str(self.brain), "add", "notes"], check=True, capture_output=True)  # read-only objects
        r = self.delete(self.brain)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(self.brain.exists(), r.stdout)
        self.assertFalse((self.data / "brain").exists())
        self.assertNotIn("myBrain", (self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.project / ".claude" / "settings.local.json").read_text(encoding="utf-8")), {"model": "x"})

    def testAProjectThatCannotBeUnlinkedStopsIt(self):
        settings = self.project / ".claude" / "settings.local.json"
        good = settings.read_text(encoding="utf-8")
        settings.write_text(good + " // my comment", encoding="utf-8")
        r = self.delete(self.brain)
        self.assertIn("not fully unlinked", r.stdout)
        self.assertTrue((self.brain / "AGENTS.md").is_file())
        self.assertTrue((self.data / "brain" / "links.json").is_file())
        settings.write_text(good, encoding="utf-8")
        self.assertEqual(self.delete(self.brain).stdout.splitlines()[-1], "[]")
        self.assertFalse(self.brain.exists())

    def testAnotherBrainKeepsItsData(self):
        other = self.root / "otherBrain"
        self.brainRun("init", str(other))
        self.brainRun("link", str(self.root / "shop2"), "--brain", str(other))
        (self.root / "shop3").mkdir()
        self.brainRun("link", str(self.root / "shop3"), "--brain", str(other))
        self.delete(self.brain)
        self.assertFalse(self.brain.exists())
        self.assertTrue((other / "AGENTS.md").is_file())
        links = json.loads((self.data / "brain" / "links.json").read_text(encoding="utf-8"))
        self.assertEqual([Path(p).name for p in links], ["shop3"])


if __name__ == "__main__":
    unittest.main()
