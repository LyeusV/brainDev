"""tools/release.py: the text of a release is the version's part of CHANGELOG.md."""

import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from tests.helpers import ROOT

sys.path.insert(0, str(ROOT / "tools"))


@unittest.skipUnless((ROOT / "tools").is_dir(), "a deployed copy")
class TestRelease(unittest.TestCase):
    def testNotes(self):
        import release  # noqa: PLC0415
        text = "# Changelog\n\nintro\n\n## 1.2.10 (2026-01-02)\n\n- ten\n\n### More\n- x\n\n## 1.2.1 (2026-01-01)\n\n- one\n"
        self.assertEqual(release.notes("1.2.10", text), "- ten\n\n### More\n- x")
        self.assertEqual(release.notes("1.2.1", text), "- one")
        self.assertEqual(release.notes("1.2", text), "")

    def testThisVersionHasNotes(self):
        import release  # noqa: PLC0415
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.assertTrue(release.notes(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")), version)


    @unittest.skipUnless((ROOT / ".git").exists(), "no git history")
    def testZipName(self):
        import release  # noqa: PLC0415
        with tempfile.TemporaryDirectory() as tmp:
            file = release.pack("1.2.3", Path(tmp))
            self.assertEqual(file.name, "LyeusV-brainDev-1.2.3.zip")
            with zipfile.ZipFile(file) as z:
                names = z.namelist()
        self.assertEqual({n.split("/")[0] for n in names}, {"LyeusV-brainDev-1.2.3"})
        self.assertIn("LyeusV-brainDev-1.2.3/runtime/brain.py", names)


if __name__ == "__main__":
    unittest.main()
