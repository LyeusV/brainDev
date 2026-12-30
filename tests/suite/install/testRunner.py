"""tools/test.py: the parts that GitHub runs on several computers are the whole suite, nothing left out and nothing twice."""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import test as runner  # noqa: E402


class TestRunner(unittest.TestCase):
    def testThePartsAreTheWhole(self):
        work = [[f"{n}"] for n in range(23)]
        for of in (1, 2, 5, 30):
            self.assertEqual(sorted(sum((runner.part(work, f"{n}/{of}") for n in range(1, of + 1)), [])), sorted(work))
        for wrong in ("0/5", "6/5"):
            self.assertRaises(ValueError, runner.part, work, wrong)

    def testGitHubRunsThemAll(self):
        text = (ROOT / ".github/workflows/test.yml").read_text(encoding="utf-8")
        jobs = re.findall(r'- \{os: ([a-z]+)-\S+, python: "([\d.]+)", part: (\S+)\}', text)
        places = {(os, python) for os, python, _ in jobs}
        self.assertEqual(places, {("windows", "3.12"), ("ubuntu", "3.12"), ("ubuntu", "3.10")})
        for place in places:
            parts = [p for *at, p in jobs if tuple(at) == place]
            of = int(parts[0].split("/")[1])
            self.assertEqual(sorted(parts), sorted([*(f"{n}/{of}" for n in range(1, of + 1)), "random"]), place)


if __name__ == "__main__":
    unittest.main()
