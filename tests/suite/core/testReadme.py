"""README.md and README.tr.md: every command is in both, every link and anchor leads somewhere, both name this version."""

import re
import unittest

from tests.helpers import ROOT, run

NAMES = ("README.md", "README.tr.md")


def anchors(text: str) -> set[str]:
    """GitHub's anchors of the headings."""
    out = set()
    for line in re.sub(r"^```.*?^```", "", text, flags=re.S | re.M).splitlines():
        if m := re.match(r"#+ (.+)", line):
            out.add(re.sub(r"[^\w\- ]", "", m.group(1).strip().lower()).replace(" ", "-"))
    return out


class TestReadme(unittest.TestCase):
    def setUp(self):
        self.texts = {name: (ROOT / name).read_text(encoding="utf-8") for name in NAMES}

    def testEveryCommandIsInBoth(self):
        commands = re.search(r"\{([\w,]+)\}", run("--help").stdout).group(1).split(",")
        self.assertGreater(len(commands), 20)
        for name, text in self.texts.items():
            self.assertEqual([c for c in commands if not re.search(rf"`{c}\b", text)], [], name)

    def testSameCommandRows(self):
        rows = [re.findall(r"^\| `([a-z]+(?: [a-z]+)?)", text, re.M) for text in self.texts.values()]
        self.assertEqual(sorted(rows[0]), sorted(rows[1]))

    def testLinksAndVersion(self):
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        for name, text in self.texts.items():
            self.assertIn(f"`{version}`", text, name)
            for target in re.findall(r"\]\(([^)\s]+)\)", text):
                if target.startswith("https://"):
                    continue
                file, _, anchor = target.partition("#")
                path = ROOT / (file or name)
                self.assertTrue(path.is_file(), (name, target))
                if anchor:
                    self.assertIn(anchor, anchors(path.read_text(encoding="utf-8")), (name, target))


if __name__ == "__main__":
    unittest.main()
