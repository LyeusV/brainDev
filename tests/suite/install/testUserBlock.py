import json
import tempfile
import unittest
from pathlib import Path
from tests.helpers import run

from install import manifest, userBlock  # noqa: E402

S, E = userBlock.START, userBlock.END
TEMPLATE = f"# brain\nmanaged line\n{S}\n{E}\n".encode()


class TestUserBlockParts(unittest.TestCase):
    def testMergeKeepsUserBytes(self):
        have = f"old managed\r\n{S}\r\n- my rule\r\n- ünïcode\r\n{E}\r\n".encode()
        out = userBlock.merge(TEMPLATE, have)
        self.assertEqual(out, f"# brain\nmanaged line\n{S}\r\n- my rule\r\n- ünïcode\r\n{E}\n".encode())

    def testMergeMissingOrBrokenGivesEmptyBlock(self):
        for have in (None, b"old file without markers", f"{S}\nx\n{S}\ny\n{E}\n".encode(), f"{E}\nx\n{S}\n".encode(),
                     f"{S}\nonly start\n".encode()):
            self.assertEqual(userBlock.merge(TEMPLATE, have), TEMPLATE, have)

    def testBroken(self):
        self.assertFalse(userBlock.broken(b"no markers"))
        self.assertFalse(userBlock.broken(TEMPLATE))
        for bad in (f"{S}\n{S}\n{E}\n", f"{S}\n{E}\n{E}\n", f"{E}\n{S}\n", f"{S}\n", f"{E}\n"):
            self.assertTrue(userBlock.broken(bad.encode()), bad)

    def testManagedIgnoresUserContentAndLineEndings(self):
        mine = userBlock.merge(TEMPLATE, f"{S}\n- rule\n{E}".encode())
        self.assertEqual(userBlock.managed(mine), userBlock.managed(TEMPLATE))
        self.assertEqual(userBlock.managed(TEMPLATE.replace(b"\n", b"\r\n")), userBlock.managed(TEMPLATE))
        self.assertNotEqual(userBlock.managed(mine.replace(b"managed line", b"edited")), userBlock.managed(TEMPLATE))


class TestDeployUserBlock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        r = run("init", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.agents = self.brain / "AGENTS.md"

    def tearDown(self):
        self.tmp.cleanup()

    def setUser(self, content: bytes, eol: bytes = b"\n"):
        text = self.agents.read_bytes()
        a, b = text.index(S.encode()) + len(S), text.index(E.encode())
        self.agents.write_bytes(text[:a] + eol + content + text[b:])

    def deploy(self):
        r = run("deploy", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def user(self) -> bytes:
        text = self.agents.read_bytes()
        return text[text.index(S.encode()) + len(S):text.index(E.encode())]

    def trashCopies(self):
        return list((self.brain / "trash").rglob("AGENTS.md")) if (self.brain / "trash").exists() else []

    def testTemplateHasOneBlock(self):
        text = self.agents.read_text(encoding="utf-8")
        self.assertEqual((text.count(S), text.count(E)), (1, 1))
        self.assertIn("win over", text)

    def testUserContentKeptTwiceNoWarning(self):
        self.setUser(b"- always answer short\n")
        self.agents.write_bytes(self.agents.read_bytes().replace(b"# brain", b"# brain old"))  # managed part outdated
        data = json.loads((self.brain / ".brain" / "manifest.json").read_text(encoding="utf-8"))
        data["files"]["AGENTS.md"] = manifest.digest("AGENTS.md", self.agents.read_bytes())  # as deployed once
        (self.brain / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        r = self.deploy()
        self.assertNotIn("warning", r.stdout)
        self.assertEqual(self.user(), b"\n- always answer short\n")
        self.assertNotIn(b"# brain old", self.agents.read_bytes())
        r = self.deploy()
        self.assertIn("already up to date", r.stdout)
        self.assertEqual(self.user(), b"\n- always answer short\n")
        self.assertEqual(self.trashCopies(), [])

    def testEditingUserBlockIsNotALocalChange(self):
        self.setUser(b"- rule one\n")
        self.assertNotIn("keep AGENTS.md", run("deploy", str(self.brain), "--check").stdout)
        self.assertEqual(manifest.localChanges(self.brain, {"AGENTS.md": b"other"}), [])

    def testCrlfKeptExactly(self):
        crlf = self.agents.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        self.agents.write_bytes(crlf)
        self.setUser(b"- rule\r\n- second\r\n", eol=b"\r\n")
        r = self.deploy()
        self.assertNotIn("warning", r.stdout)  # line endings alone are no change
        self.assertEqual(self.user(), b"\r\n- rule\r\n- second\r\n")
        self.assertIn("already up to date", self.deploy().stdout)

    def testMissingMarkersInsertEmptyBlock(self):
        text = self.agents.read_text(encoding="utf-8")
        old = text[:text.index("## User rules")].rstrip() + "\n"  # an AGENTS.md from before the block
        self.agents.write_text(old, encoding="utf-8")
        data = json.loads((self.brain / ".brain" / "manifest.json").read_text(encoding="utf-8"))
        data["files"]["AGENTS.md"] = manifest.sha(old.encode())  # old manifests hash the whole file
        (self.brain / ".brain" / "manifest.json").write_text(json.dumps(data), encoding="utf-8")
        r = self.deploy()
        self.assertNotIn("warning", r.stdout)
        self.assertEqual(self.user().strip(), b"")
        self.assertEqual(self.trashCopies(), [])

    def testBrokenMarkersBackedUpAndWarned(self):
        self.setUser(f"- my rule\n{S}\n- doubled\n".encode())
        before = self.agents.read_bytes()
        self.assertIn("markers broken", run("deploy", str(self.brain), "--check").stdout)
        r = self.deploy()
        self.assertIn("markers were broken", r.stdout)
        copies = self.trashCopies()
        self.assertEqual([c.read_bytes() for c in copies], [before])
        self.assertEqual(self.user().strip(), b"")
        self.assertFalse(userBlock.broken(self.agents.read_bytes()))
        self.assertIn("already up to date", self.deploy().stdout)

    def testManagedEditStillKeptWithUserBlock(self):
        self.setUser(b"- mine\n")
        self.agents.write_bytes(self.agents.read_bytes().replace(b"# brain", b"# my brain"))
        r = self.deploy()
        self.assertIn("AGENTS.md was changed in the brain", r.stdout)
        self.assertEqual(len(self.trashCopies()), 1)
        self.assertEqual(self.user(), b"\n- mine\n")


if __name__ == "__main__":
    unittest.main()
