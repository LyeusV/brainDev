"""brain delete (install/remove.py): nothing without the typed name, nothing left after it, other brains untouched."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from tests.helpers import BRAIN, run  # noqa: F401

from core import paths  # noqa: E402
from install import remove, update  # noqa: E402
from search import index  # noqa: E402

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

    def testDataOfDeletedBrainsDoesNotCount(self):  # a left-over path or folder kept the data folder alive for ever
        data = self.data / "brain"
        for key, days in (("0" * 12, 60), (index.brainKey(self.root / "deleted"), 0)):
            (data / "undo" / key).mkdir(parents=True)
            for f in ((data / "undo" / key / "x.json"), data / "undo" / key):
                f.touch()
                os.utime(f, (time.time() - days * 86400,) * 2)
        (data / "update.json").write_text(json.dumps({"checked": {str(self.root / "deleted"): "2026-12-01", str(self.brain): "2026-12-02"}}))
        r = self.delete(self.brain)
        self.assertEqual(r.stdout.splitlines()[-1], "[]", r.stderr)
        self.assertFalse(data.exists())

    def testABrainInUseKeepsItsData(self):
        data = self.data / "brain"
        (data / "undo" / ("0" * 12)).mkdir(parents=True)  # path not known, used today
        (data / "backups" / "other-12345678" / "2026-01-01-0000").mkdir(parents=True)
        (data / "update.json").write_text(json.dumps({"checked": {str(self.brain): "2026-12-02"}}))
        self.delete(self.brain)
        self.assertFalse(self.brain.exists())
        self.assertTrue((data / "undo" / ("0" * 12)).is_dir())
        self.assertTrue((data / "backups" / "other-12345678").is_dir())
        self.assertEqual([p.name for p in (data / "backups").iterdir()], ["other-12345678"])
        self.assertEqual(json.loads((data / "update.json").read_text())["checked"], {})


class TestStubs(unittest.TestCase):
    """Everything that deletes is replaced here."""

    def testNeverADriveOrTheHomeFolder(self):
        home = Path.home().resolve()
        with mock.patch.object(remove, "drop") as drop, mock.patch.object(remove.shutil, "rmtree") as rmtree, \
                mock.patch.object(remove.links, "unlink") as unlink, mock.patch.object(remove.paths, "isBrain", return_value=True), \
                mock.patch.object(remove.pathSetup, "run") as path, mock.patch.object(remove.hotkey, "run") as key, \
                mock.patch.object(remove, "plan", side_effect=AssertionError):
            for place in (Path(home.anchor), home, home.parent, Path(str(home).upper() if os.name == "nt" else home), BRAIN.parent.parent):
                for act in (remove.run, remove.delete):
                    with self.assertRaises(SystemExit) as e:
                        act(place)
                    self.assertIn("nothing deleted", str(e.exception.code))
            for stub in (drop, rmtree, unlink, path, key):
                stub.assert_not_called()

    def testOldPathsAreForgotten(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            here, deleted, recent = root / "here", root / "deleted", root / "recent"
            here.mkdir()
            (root / "data" / "undo" / index.brainKey(deleted)).mkdir(parents=True)
            (root / "data" / "undo" / index.brainKey(recent)).mkdir(parents=True)
            state = root / "update.json"
            state.write_text(json.dumps({"checked": {str(deleted): "2026-01-01", str(recent): "2026-12-09", str(here): "2026-01-01"}}))
            with mock.patch.object(update, "STATE_FILE", state), mock.patch.object(update, "API", "x"), \
                    mock.patch.object(update, "release", return_value={"version": "0.0.1"}), mock.patch.object(paths, "DATA_DIR", root / "data"):
                update.notice(here, datetime(2026, 12, 10, 9, 0))
            self.assertEqual(json.loads(state.read_text())["checked"], {str(recent): "2026-12-09", str(here): "2026-12-10"})
            self.assertEqual([p.name for p in (root / "data" / "undo").iterdir()], [index.brainKey(recent)])


if __name__ == "__main__":
    unittest.main()
