"""0.10.0: deploy removes the old web venv (packages only) from the disposable data folder. Remove before 1.0.0."""

import tempfile
import unittest
from pathlib import Path

from tests.helpers import DATA  # noqa: F401  (sets the test data folder first)
from install import deploy


class TestOldWebVenv(unittest.TestCase):
    def testRemovedOnlyWhenItIsAVenv(self):
        with tempfile.TemporaryDirectory() as tmp:
            venv = Path(tmp) / "web" / "venv"
            (venv / "Lib").mkdir(parents=True)
            (venv / "Lib" / "x.py").write_bytes(b"")
            deploy.dropOldWebVenv(venv)  # no pyvenv.cfg: not ours, left
            self.assertTrue(venv.is_dir())
            (venv / "pyvenv.cfg").write_bytes(b"home = x\n")
            deploy.dropOldWebVenv(venv)
            self.assertFalse((Path(tmp) / "web").exists())  # web/ was empty after it: removed too
            (Path(tmp) / "web" / "venv").mkdir(parents=True)
            (Path(tmp) / "web" / "keep").mkdir()
            (Path(tmp) / "web" / "venv" / "pyvenv.cfg").write_bytes(b"")
            deploy.dropOldWebVenv(venv)
            self.assertEqual([p.name for p in (Path(tmp) / "web").iterdir()], ["keep"])
            deploy.dropOldWebVenv(venv)  # nothing there: nothing happens

    def testDefaultIsTheDataFolder(self):
        self.assertEqual(deploy.OLD_WEB_VENV, deploy.paths.DATA_DIR / "web" / "venv")


if __name__ == "__main__":
    unittest.main()
