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
        for rel in ["AGENTS.md", ".brain/brain.py", ".brain/hooks/sessionStart.py", ".claude/skills/brain-doctor/SKILL.md"]:
            self.assertEqual(files[rel], manifest.digest(rel, (self.target / rel).read_bytes()), rel)
        self.assertNotIn(".brain/manifest.json", files)
        self.assertNotIn(".brain/version.txt", files)
        for rel in ("memory/profile.md", ".claude/settings.json", ".codex/hooks.json", ".agents/hooks.json"):  # the user's too
            self.assertNotIn(rel, files)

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

    def testNoManifestShippedVersionNotKept(self):
        (self.target / ".brain" / "manifest.json").unlink()
        agents = self.target / "AGENTS.md"
        agents.write_bytes(agents.read_bytes().replace(b"\n", b"\r\n"))  # same text, other line endings
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.target / "trash").exists())
        self.assertTrue((self.target / ".brain" / "manifest.json").is_file())

    def testNoManifestChangedFileKept(self):  # review 3 risk 5: first deploy after 0.3
        (self.target / ".brain" / "manifest.json").unlink()
        (self.target / "AGENTS.md").write_text("old\n- my own rule\n", encoding="utf-8")
        check = run("deploy", str(self.target), "--check")
        self.assertIn("keep AGENTS.md (no manifest", check.stdout)
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("user rules block", r.stdout)
        copies = list((self.target / "trash").rglob("AGENTS.md"))
        self.assertEqual([c.read_text(encoding="utf-8") for c in copies], ["old\n- my own rule\n"])

    def testUnshippedFilesNeverDeleted(self):  # review 3 bug 4
        mine = self.target / ".claude" / "skills" / "brain-mine" / "SKILL.md"
        notes = self.target / ".claude" / "skills" / "brain-recap" / "myNotes.md"
        for f in (mine, notes):
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("mine\n", encoding="utf-8")
        check = run("deploy", str(self.target), "--check")
        self.assertNotIn("remove .claude/skills/brain-mine", check.stdout)
        self.assertIn("leave .claude/skills/brain-mine/SKILL.md", check.stdout)
        (self.target / "AGENTS.md").write_bytes((self.target / "AGENTS.md").read_bytes() + b"\n")  # something to do
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((mine.read_text(encoding="utf-8"), notes.read_text(encoding="utf-8")), ("mine\n", "mine\n"))
        self.assertNotIn(".claude/skills/brain-mine/SKILL.md", self.data()["files"])

    def testUnshippedFilesWithoutManifestGoToTrash(self):  # review 3 bug 4: old brain, old runtime files
        (self.target / ".brain" / "manifest.json").unlink()
        old = self.target / ".brain" / "oldContext.py"
        mine = self.target / ".agents" / "skills" / "brain-mine" / "SKILL.md"
        mine.parent.mkdir(parents=True)
        for f in (old, mine):
            f.write_text("x = 1\n", encoding="utf-8")
        check = run("deploy", str(self.target), "--check")
        self.assertIn("trash .brain/oldContext.py", check.stdout)
        r = run("deploy", str(self.target))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(old.exists())
        self.assertFalse(mine.exists())
        for name in ("oldContext.py", "SKILL.md"):
            copies = [c for c in (self.target / "trash").rglob(name) if "brain-mine" in c.parts or name != "SKILL.md"]
            self.assertEqual([c.read_text(encoding="utf-8") for c in copies], ["x = 1\n"], name)

    def testHashIgnoresLineEndings(self):  # review 3 risk 6
        text = b"a\nb\n"
        self.assertEqual(manifest.digest(".brain/x.py", text), manifest.digest(".brain/x.py", text.replace(b"\n", b"\r\n")))
        skill = self.target / ".claude" / "skills" / "brain-doctor" / "SKILL.md"
        skill.write_bytes(skill.read_bytes().replace(b"\n", b"\r\n"))  # e.g. a git sync with autocrlf
        check = run("deploy", str(self.target), "--check")
        self.assertNotIn("keep .claude/skills/brain-doctor", check.stdout)

    def testManifestVersionMustMatch(self):  # review 3 risk 9: crash between version.txt and manifest.json
        data = self.data()
        data["version"] = "0.0.1"
        (self.target / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        r = run("deploy", str(self.target))
        self.assertNotIn("already up to date", r.stdout)
        self.assertNotEqual(self.data()["version"], "0.0.1")
        self.assertIn("already up to date", run("deploy", str(self.target)).stdout)

    def testFormatKeptAndNewerWarned(self):
        data = self.data()
        data["format"] = manifest.FORMAT + 1
        (self.target / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        r = run("deploy", str(self.target), "--check")
        self.assertIn("newer than this brainDev knows", r.stdout)

    def testBrainFormat(self):  # deploy warns when a brain's format is newer than this runtime knows
        brain = Path(self.tmp.name) / "fmt"
        (brain / ".brain").mkdir(parents=True)
        self.assertEqual(manifest.brainFormat(brain), manifest.FORMAT)  # no manifest: a new brain, current format
        for value, want in [(manifest.FORMAT + 1, manifest.FORMAT + 1), (True, manifest.FORMAT), ("2", manifest.FORMAT)]:
            manifest.path(brain).write_text(json.dumps({"format": value}), encoding="utf-8")
            self.assertEqual(manifest.brainFormat(brain), want, value)


if __name__ == "__main__":
    unittest.main()
