"""Files panel: browse any visible folder, open and save text files, never hidden or system parts."""

import unittest

from tests.suite.web.testWeb import Brain
from web.panels import files, notes
from web.panels.base import PanelError


class TestFilesPanel(Brain):
    def testBrowse(self):
        self.write("projects/demo/a.md", "# A\n")
        self.write("projects/demo/data.bin", "x")
        root = files.data(self.store, {})
        self.assertEqual(root["kind"], "dir")
        names = [e["name"] for e in root["entries"]]
        self.assertIn("projects", names)
        self.assertNotIn(".brain", names)
        self.assertIn("projects/demo", root["tree"])
        d = files.data(self.store, {"path": "projects/demo"})
        self.assertEqual([(e["name"], e["text"]) for e in d["entries"]], [("a.md", True), ("data.bin", False)])
        self.assertNotIn("folders", d)
        f = files.data(self.store, {"path": "projects/demo/a.md"})
        self.assertEqual((f["kind"], f["text"]), ("file", "# A\n"))
        self.assertIsNone(files.data(self.store, {"path": "projects/demo/data.bin"})["text"])

    def testPictureAndPdf(self):
        (self.brain / "inbox").mkdir(exist_ok=True)
        for name in ("a.JPG", "b.pdf", "c.svg", "d.html", "e.md"):
            (self.brain / "inbox" / name).write_bytes(b"\xff\x00" + name.encode())
        self.assertEqual({e["name"]: e["shown"] for e in files.data(self.store, {"path": "inbox"})["entries"]},
                         {"a.JPG": "image", "b.pdf": "pdf", "c.svg": "", "d.html": "", "e.md": ""})
        self.assertEqual(files.raw(self.store, {"path": "inbox/a.JPG"}),
                         (self.store.anyPath("inbox/a.JPG"), "image/jpeg", {"Content-Disposition": "inline; filename*=UTF-8''a.JPG"}))
        self.write("trash/x/p.png", "x")
        self.write(".brain/p.png", "x")
        for bad in ("inbox/c.svg", "inbox/d.html", "inbox/e.md", "inbox", "", "trash/x/p.png", ".brain/p.png", "../p.png"):
            with self.assertRaises(PanelError, msg=bad) as e:
                files.raw(self.store, {"path": bad})
            self.assertIn(e.exception.status, (403, 404))

    def testLinkToAFile(self):
        """[[name.ext]] in a note, as in Obsidian: next to the note, from the brain's root, or by its name anywhere."""
        self.write("projects/demo/costs.csv", "a,b\n")
        self.write("resources/costs.csv", "far\n")
        self.write("private/pin.csv", "x\n")
        self.write("trash/x/gone.csv", "x\n")
        ask = lambda name, note="projects/demo/demo.md": files.data(self.store, {"name": name, "from": note})["path"]  # noqa: E731
        self.assertEqual(ask("costs.csv"), "projects/demo/costs.csv")
        self.assertEqual(ask("resources/costs.csv"), "resources/costs.csv")
        self.assertEqual(ask("Demo/Costs.csv", "notes/x.md"), "projects/demo/costs.csv")
        self.assertEqual(files.place(self.store, {"name": "costs.csv", "from": "notes/x.md"}), "resources/costs.csv")
        self.assertEqual(files.place(self.store, {"name": "none.csv"}), "none.csv")
        for bad in ("gone.csv", "none.csv", "../../x.csv", ".brain/version.txt"):
            with self.assertRaises(PanelError, msg=bad) as e:
                ask(bad)
            self.assertIn(e.exception.status, (403, 404))

    def testRefused(self):
        self.write("trash/x/a.md", "gone\n")
        for bad in (".brain/manifest.json", "../x", "a/../../x", ".git", "C:/Windows", "Trash", "Trash/x/a.md",
                    "trash./x/a.md", "TRASH ", "notes/a.md.", "Private"[:0] + "trash"):
            with self.assertRaises(PanelError, msg=bad) as e:
                files.data(self.store, {"path": bad})
            self.assertIn(e.exception.status, (403, 404))
        with self.assertRaises(PanelError):
            notes.create(self.store, {"folder": "Trash", "text": "x"})
        with self.assertRaises(PanelError):
            files.save(self.store, {"path": ".brain/manifest.json", "text": "{}", "hash": ""})

    def testSave(self):
        self.write("knowledge/x.txt", "one\n")
        self.write("knowledge/c.json", "{}\n")
        f = files.data(self.store, {"path": "knowledge/x.txt"})
        n = files.save(self.store, {"path": "knowledge/x.txt", "text": "two\r\n", "hash": f["hash"]})
        self.assertEqual((self.brain / "knowledge/x.txt").read_bytes(), b"two\n")
        with self.assertRaises(PanelError) as e:
            files.save(self.store, {"path": "knowledge/x.txt", "text": "three", "hash": f["hash"]})
        self.assertEqual(e.exception.code, "changedMeanwhile")
        self.assertEqual(n["text"], "two\n")
        j = files.data(self.store, {"path": "knowledge/c.json"})
        with self.assertRaises(PanelError) as e:
            files.save(self.store, {"path": "knowledge/c.json", "text": "{bad", "hash": j["hash"]})
        self.assertEqual(e.exception.code, "badJson")

    def testEncodings(self):
        (self.brain / "knowledge").mkdir(exist_ok=True)
        (self.brain / "knowledge/w.csv").write_bytes("a;ü\r\n".encode("cp1252"))
        f = files.data(self.store, {"path": "knowledge/w.csv"})
        self.assertIsNone(f["text"])
        self.assertTrue(f["notUtf8"])
        (self.brain / "knowledge/b.txt").write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\n")
        f = files.data(self.store, {"path": "knowledge/b.txt"})
        self.assertEqual(f["text"], "one\ntwo\n")
        files.save(self.store, {"path": "knowledge/b.txt", "text": "one\nthree\n", "hash": f["hash"]})
        self.assertEqual((self.brain / "knowledge/b.txt").read_bytes(), b"\xef\xbb\xbfone\r\nthree\r\n")

    def testTrash(self):
        self.write("knowledge/old.txt", "x\n")
        out = files.trashFile(self.store, {"path": "knowledge/old.txt"})
        self.assertFalse((self.brain / "knowledge/old.txt").exists())
        self.assertTrue(out["trashed"])


if __name__ == "__main__":
    unittest.main()
