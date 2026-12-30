"""`brain status`: one line per part; a part that fails never hides the others."""

import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from tests import ready
from tests.helpers import run

from core import names  # noqa: E402
from doctor import status  # noqa: E402
from tasks import tasks  # noqa: E402


class TestStatus(unittest.TestCase):
    def testLines(self):
        with tempfile.TemporaryDirectory() as tmp:
            brain = Path(tmp) / "brain"
            ready.brain(brain)
            today, before = date.today(), date.today() - timedelta(days=1)
            (brain / names.dayRel("plans", f"{today}")).write_text("## Plan\n- [ ] a\n- [x] b\n", encoding="utf-8")
            (brain / names.dayRel("plans", f"{before}")).write_text("## Plan\n- [ ] old\n", encoding="utf-8")
            tasks.add(brain, "t", due=f"{before}")
            r = run("status", "--brain", str(brain))
            self.assertEqual(r.returncode, 0, r.stderr)
            got = dict(line.split(None, 1) for line in r.stdout.splitlines())
            self.assertEqual(list(got), ["version", "health", "plan", "tasks", "inbox", "sync"])
            self.assertEqual((got["plan"], got["tasks"], got["inbox"], got["sync"]), ("1 open of 2 today, 1 late", "1 open, 1 late", "empty", "off"))
            with mock.patch("sync.sync.status", side_effect=OSError):
                self.assertIn("could not be read (OSError)", status.lines(brain)[-1])


if __name__ == "__main__":
    unittest.main()
