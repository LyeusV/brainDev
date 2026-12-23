"""Plans screen: plan item notes, promote, task descriptions (the review cases)."""

import unittest

from tests.suite.web.testWeb import NOW, Brain
from tasks import tasks as taskNotes
from web.panels import plans
from web.panels import trash as trashPanel
from web.panels.base import PanelError

DAY = f"{NOW:%Y-%m-%d}"


class TestTaskNotes(Brain):
    def item(self, text, day=DAY):
        d = next(x for x in plans.data(self.store, {})["days"] if x["day"] == day)
        return next(i for i in d["items"] if i["text"] == text)

    def plan(self, day=DAY):
        return (self.brain / f"plans/plan-{day}.md").read_text(encoding="utf-8")

    def testNotesWithListLines(self):
        plans.add(self.store, {"text": "one", "day": DAY})
        notes = "first\n- bullet\n# head\n- [ ] not an item"
        for _ in range(2):  # saved twice: never copied again
            i = self.item("one")
            plans.editItem(self.store, {"day": DAY, "line": i["line"], "text": "one", "notes": notes})
        self.assertEqual(self.item("one")["notes"], notes)
        self.assertEqual(self.plan().count("- bullet"), 1)
        self.assertEqual([x["text"] for d in plans.data(self.store, {})["days"] for x in d["items"]], ["one"])

    def testMoveKeepsNotesAndLeavesNothing(self):
        plans.add(self.store, {"text": "one", "day": DAY})
        i = self.item("one")
        plans.editItem(self.store, {"day": DAY, "line": i["line"], "text": "one", "notes": "a\n- b"})
        i = self.item("one")
        plans.editItem(self.store, {"day": DAY, "line": i["line"], "text": "one", "newDay": "2026-12-20"})
        self.assertNotIn("one", self.plan())
        self.assertNotIn("  a", self.plan())
        self.assertEqual(self.item("one", "2026-12-20")["notes"], "a\n- b")

    def testDeleteRestoreCrlf(self):
        plans.add(self.store, {"text": "one", "day": DAY})
        path = self.brain / f"plans/plan-{DAY}.md"
        path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
        i = self.item("one")
        out = plans.deleteItem(self.store, {"day": DAY, "line": i["line"], "text": "one"})
        trashPanel.restore(self.store, {"id": out["trashed"]})
        self.assertEqual(self.item("one")["text"], "one")

    def testHiddenCommentStays(self):
        rel = taskNotes.add(self.brain, "ship")
        path = self.brain / rel
        path.write_text(path.read_text(encoding="utf-8").replace("## Notes\n", "## Notes\nfirst\n<!-- agent: tried the zip,\nit fails -->\nlast\n"), encoding="utf-8")
        self.assertEqual(taskNotes.find(self.brain, rel)["description"], "first\n\nlast")
        for value in ("changed", ""):
            taskNotes.edit(self.brain, rel, taskNotes.find(self.brain, rel)["hash"], notes=value)
            self.assertEqual(taskNotes.find(self.brain, rel)["description"], value)
            self.assertEqual(path.read_text(encoding="utf-8").count("<!-- agent: tried the zip,\nit fails -->"), 1)

    def testStatusAsSomebodyWroteIt(self):
        rel = taskNotes.add(self.brain, "ship", status="active")
        path = self.brain / rel
        text = path.read_text(encoding="utf-8")
        for written, means in (("Active", "active"), ("'waiting'", "waiting"), ("active  # now", "active"), ("in progress", "inbox"), ("", "inbox")):
            path.write_text(text.replace("status: active", f"status: {written}\n# a comment, no title"), encoding="utf-8")
            t = taskNotes.find(self.brain, rel)
            self.assertEqual((t["status"], t["title"]), (means, "ship"), written)

    def testPromoteDoneNeedsProof(self):
        plans.add(self.store, {"text": "ship", "day": DAY})
        i = self.item("ship")
        body = {"day": DAY, "line": i["line"], "text": "ship", "status": "done", "doneWhen": "it runs"}
        with self.assertRaises(PanelError) as e:
            plans.promote(self.store, body)
        self.assertEqual(e.exception.code, "needProof")
        out = plans.promote(self.store, {**body, "proof": "seen running", "notes": "n1"})
        t = taskNotes.find(self.brain, out["task"])
        self.assertEqual(t["status"], "done")
        self.assertTrue(t["done"])
        text = (self.brain / out["task"]).read_text(encoding="utf-8")
        self.assertIn("seen running", text)
        self.assertIn("n1", text)

    def testDescriptionWithHeadings(self):
        rel = taskNotes.add(self.brain, "x", notes="intro\n## Sub\nmore")
        self.assertEqual(taskNotes.description((self.brain / rel).read_text(encoding="utf-8")), "intro\n## Sub\nmore")
        t = taskNotes.find(self.brain, rel)
        taskNotes.edit(self.brain, rel, t["hash"], notes="intro\n## Sub\nmore\nextra")
        text = (self.brain / rel).read_text(encoding="utf-8")
        self.assertEqual(text.count("## Sub"), 1)
        self.assertEqual(taskNotes.description(text), "intro\n## Sub\nmore\nextra")


if __name__ == "__main__":
    unittest.main()
