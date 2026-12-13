"""Only string logic; the registry is never touched in tests."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "runtime"))
from install import pathSetup  # noqa: E402

ENTRY = r"C:\LyeusV\brain\.brain"
BASE = r"C:\a;%USERPROFILE%\bin;;C:\b\\"  # empty entry and trailing backslash must survive


class TestPathSetup(unittest.TestCase):
    def testAddKeepsRestExactly(self):
        self.assertEqual(pathSetup.withEntry(BASE, ENTRY), BASE + ";" + ENTRY)
        self.assertEqual(pathSetup.withEntry("C:\\a;", ENTRY), "C:\\a;" + ENTRY)

    def testAddTwiceNoDuplicate(self):
        once = pathSetup.withEntry(BASE, ENTRY)
        self.assertEqual(pathSetup.withEntry(once, ENTRY.lower() + "\\"), once)

    def testRemoveRestoresExactly(self):
        self.assertEqual(pathSetup.withoutEntry(pathSetup.withEntry(BASE, ENTRY), ENTRY), BASE)
        middle = "C:\\a;" + ENTRY + ";C:\\b"
        self.assertEqual(pathSetup.withoutEntry(middle, ENTRY), "C:\\a;C:\\b")

    def testEmpty(self):
        self.assertEqual(pathSetup.withEntry("", ENTRY), ENTRY)
        self.assertEqual(pathSetup.withoutEntry(ENTRY, ENTRY), "")


if __name__ == "__main__":
    unittest.main()
