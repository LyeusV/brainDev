import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tests.helpers import run

from install import manifest, migrate  # noqa: E402


def quiet(fn, *args):
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        code = fn(*args)
    return code, out.getvalue()


class TestMigrate(unittest.TestCase):
    """Format 2 is the first format: no steps yet; the frame stays for the next format change."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        r = run("init", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def testNewBrainNothingToDo(self):
        self.assertEqual(manifest.brainFormat(self.brain), manifest.FORMAT)
        self.assertEqual(migrate.pending(self.brain), [])
        code, out = quiet(migrate.run, self.brain, True)
        self.assertEqual(code, 0)
        self.assertIn("nothing to migrate", out)

    def testNewerFormatRefused(self):
        migrate.setFormat(self.brain, 9)
        code, out = quiet(migrate.run, self.brain, False)
        self.assertEqual(code, 1)
        self.assertIn("newer", out)


if __name__ == "__main__":
    unittest.main()
