"""6.1 the test run never uses the real %LOCALAPPDATA%\\brain."""

import os
import tempfile
import unittest
from pathlib import Path
from tests import helpers
from core import paths


class TestIsolation(unittest.TestCase):
    def testDataDirIsTemporary(self):
        tmp = Path(tempfile.gettempdir()).resolve()
        self.assertEqual(Path(os.environ["LOCALAPPDATA"]).resolve(), Path(helpers.DATA.name).resolve())
        self.assertTrue(Path(helpers.DATA.name).resolve().is_relative_to(tmp))
        self.assertTrue(paths.DATA_DIR.resolve().is_relative_to(tmp))
        self.assertNotIn("BRAIN_SKIP", os.environ)


if __name__ == "__main__":
    unittest.main()
