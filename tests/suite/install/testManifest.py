import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from tests.helpers import run

from install import manifest  # noqa: E402


class TestManifest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.target = Path(self.tmp.name) / "brain"
        r = run("init", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def data(self):
        return json.loads((self.target / ".brain" / "manifest.json").read_text(encoding="utf-8"))

    def testWrittenWithHashes(self):
        data = self.data()
        self.assertEqual(data["format"], manifest.brainFormat(self.target))
        self.assertTrue(data["version"])
        files = data["files"]
        for rel in ["AGENTS.md", ".claude/settings.json", ".brain/brain.py", ".brain/hooks/sessionStart.py",
                    ".claude/skills/brain-doctor/SKILL.md", ".codex/hooks.json"]:
            self.assertEqual(files[rel], hashlib.sha256((self.target / rel).read_bytes()).hexdigest(), rel)
        self.assertNotIn(".brain/manifest.json", files)
        self.assertNotIn(".brain/version.txt", files)
        self.assertNotIn("memory/profile.md", files)

    def testLocalChangeGoesToTrash(self):
        agents = self.target / "AGENTS.md"
        agents.write_text("my own edit", encoding="utf-8")
        check = run("deploy", str(self.target), "--check")
        self.assertIn("keep AGENTS.md", check.stdout)
        self.assertEqual(agents.read_text(encoding="utf-8"), "my own edit")
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("AGENTS.md was changed in the brain", r.stdout)
        copies = list((self.target / "trash").rglob("AGENTS.md"))
        self.assertEqual([c.read_text(encoding="utf-8") for c in copies], ["my own edit"])
        self.assertNotEqual(agents.read_text(encoding="utf-8"), "my own edit")

    def testUnchangedFilesNotKept(self):
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("was changed in the brain", r.stdout)
        self.assertFalse((self.target / "trash").exists())

    def testRemovedManagedFileKept(self):
        old = self.target / ".brain" / "oldModule.py"
        old.write_text("x = 1\n", encoding="utf-8")
        data = self.data()
        data["files"][".brain/oldModule.py"] = "0" * 64  # deployed once, then edited
        (self.target / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(old.exists())
        self.assertEqual(len(list((self.target / "trash").rglob("oldModule.py"))), 1)

    def testNoManifestNothingKept(self):
        (self.target / ".brain" / "manifest.json").unlink()
        (self.target / "AGENTS.md").write_text("old", encoding="utf-8")
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.target / "trash").exists())
        self.assertTrue((self.target / ".brain" / "manifest.json").is_file())

    def testFormatKeptAndNewerWarned(self):
        data = self.data()
        data["format"] = manifest.FORMAT + 1
        (self.target / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        r = run("deploy", str(self.target), "--check")
        self.assertIn("newer than this brainDev knows", r.stdout)

    def testLayoutFormat(self):
        brain = Path(self.tmp.name) / "layout"
        (brain / "daily").mkdir(parents=True)
        self.assertEqual(manifest.layoutFormat(brain), 0)
        (brain / "plans").mkdir()
        (brain / "diary").mkdir()
        self.assertEqual(manifest.layoutFormat(brain), 0)
        (brain / "daily").rmdir()
        self.assertEqual(manifest.layoutFormat(brain), 1)
        self.assertEqual(manifest.brainFormat(brain), 1)  # no manifest: from the layout


if __name__ == "__main__":
    unittest.main()
