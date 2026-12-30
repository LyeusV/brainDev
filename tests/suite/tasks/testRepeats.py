"""Plan items that come again (runtime/tasks/repeats.py), their notices (runtime/notify/plans.py) and the page's actions."""

import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

from tests.helpers import ROOT
from core import settings  # noqa: E402
from notify import plans as notices  # noqa: E402
from sync import merge  # noqa: E402
from tasks import planItems, repeats  # noqa: E402
from trash import trash  # noqa: E402
from web.panels import plans  # noqa: E402
from web.panels.base import PanelError  # noqa: E402
from web.store import Store  # noqa: E402

RENT = "- monthly, 2026-08-31: Pay the rent ^ra1b2c3\n  - remind: 7 days before\n  - not on: 2027-02-28\n  - checked: 2026-11-30\n  bank app\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="bt ")
        self.addCleanup(self.tmp.cleanup)
        self.brain = Path(self.tmp.name).resolve() / "brain"
        (self.brain / "plans").mkdir(parents=True)
        self.now = datetime(2026, 12, 29, 10, 0)
        self.store = Store(self.brain, lambda: self.now)

    def note(self, text=None):
        if text is not None:
            (self.brain / repeats.REL).write_bytes((repeats.START + text).encode())
        return (self.brain / repeats.REL).read_text("utf-8")

    def plan(self, day):
        f = self.brain / f"plans/plan-{day}.md"
        return [(b.done, b.text) for b in planItems.items(f.read_text("utf-8"))] if f.exists() else None


class TestRepeats(Base):
    def testDays(self):
        for c in json.loads((ROOT / "web/test/repeatCases.json").read_text("utf-8")):
            r = repeats.Repeat("abc", c["every"], c["day"], "x", skip=set(c.get("skip", [])))
            self.assertEqual([f"{d}" for d in repeats.days(r, date.fromisoformat(c["since"]), date.fromisoformat(c["until"]))], c["days"], c)

    def testTheNoteStaysAsItIs(self):
        text = repeats.START + RENT + "- weekly, 2026-12-30: Rubbish\n- weekly, 2026-13-30: no day\n\nA word of mine\n"
        r, w = repeats.parse(text)
        self.assertEqual((r.key, r.every, r.day, r.text, r.remind, r.skip, r.checked, r.notes), ("ra1b2c3", "monthly", "2026-08-31", "Pay the rent", 7, {"2027-02-28"}, "2026-11-30", ["  bank app"]))
        self.assertEqual("\n".join(r.lines()) + "\n", RENT)
        self.assertEqual((w.text, w.remind, w.key[0]), ("Rubbish", None, "x"))
        self.assertEqual(repeats.change(text, w.key, lambda x: None), text.replace("- weekly, 2026-12-30: Rubbish\n", ""))
        both = repeats.parse(RENT + RENT.replace("rent", "house rent"))  # sync kept two versions
        self.assertEqual(len({x.key for x in both}), 2)
        self.assertEqual(repeats.parse("```\n" + RENT + "```\n"), [])
        self.assertEqual(repeats.parse(repeats.START), [])  # what the note says about itself is no repeat

    def testBroughtOnce(self):
        self.note(RENT)
        for day, want in ((date(2026, 12, 30), None), (date(2026, 12, 31), [(False, "Pay the rent")])):
            repeats.bring(self.brain, day)
            self.assertEqual(self.plan("2026-12-31"), want)
        self.assertIn("  - checked: 2026-12-31\n", self.note())
        self.assertIn("  bank app", (self.brain / "plans/plan-2026-12-31.md").read_text("utf-8"))
        (self.brain / "plans/plan-2026-12-31.md").write_text("# x\n\n## Plan\n", encoding="utf-8")  # deleted by the user: it does not come back
        self.assertEqual(repeats.bring(self.brain, date(2026, 12, 31)), [])
        self.assertEqual(self.plan("2026-12-31"), [])

    def testCutOffInBetween(self):
        self.note(RENT)

        def write(path, *more):
            if path.name == "repeats.md":
                raise OSError("held")
            return real(path, *more)
        real = repeats.fsUtil.rewrite
        with self.assertRaises(OSError):
            repeats.bring(self.brain, date(2026, 12, 31), write)
        repeats.bring(self.brain, date(2027, 1, 2))
        self.assertEqual(self.plan("2026-12-31"), [(False, "Pay the rent")])

    def testAwayForWeeks(self):
        """One late item, not one for each week; and one an agent wrote with an old first day begins today."""
        self.note("- weekly, 2026-12-01: Rubbish ^abc\n  - checked: 2026-12-01\n- yearly, 1999-03-02: Birthday\n- weekly, 2026-12-22: Today\n")
        repeats.bring(self.brain, date(2026, 12, 29))
        self.assertEqual([self.plan(f"2026-12-{d:02}") for d in (8, 15, 22, 29)], [None, None, None, [(False, "Rubbish"), (False, "Today")]])
        self.assertIsNone(self.plan("2026-03-02"))
        self.assertEqual([r.checked for r in repeats.read(self.brain)], ["2026-12-29", "2026-12-28", "2026-12-29"])

    def testTwoComputers(self):
        """Both write it the same morning; sync makes one of it, in the plan and in the list."""
        self.note(RENT)
        base, files, sides = self.note().encode(), (repeats.REL, "plans/plan-2026-12-31.md"), []
        for own in ("Call", "Read"):
            self.note(RENT)
            (self.brain / files[1]).write_text(f"# 2026-12-31\n\n## Plan\n- [ ] {own}\n", encoding="utf-8")
            repeats.bring(self.brain, date(2026, 12, 31))
            sides.append([(self.brain / f).read_bytes() for f in files])
        text, other = merge.combine(files[1], b"# 2026-12-31\n\n## Plan\n", sides[0][1], sides[1][1])
        self.assertIsNone(other)
        self.assertEqual(sorted(b.text for b in planItems.items(text.decode())), ["Call", "Pay the rent", "Read"])
        text, other = merge.combine(files[0], base, sides[0][0], sides[1][0])
        self.assertIsNone(other)
        self.assertEqual([(r.key, r.checked, r.skip) for r in repeats.parse(text.decode())], [("ra1b2c3", "2026-12-31", {"2027-02-28"})])

    def testBothSidesChangeOne(self):
        """The computer brings it while the phone changes, leaves out a day of, or deletes it: one repeat, with all of it."""
        base = repeats.START + RENT + "- weekly, 2026-12-30: Rubbish ^r2x\n\nA word of mine\n"
        pc = repeats.change(base, "ra1b2c3", lambda r: repeats.noted(r, "2026-12-31"))

        def phone(r):
            r.text, r.remind, r.skip = "House rent", None, {"2027-01-31"}
            return r
        for one, two in ((pc, repeats.change(base, "ra1b2c3", phone)), (repeats.change(base, "ra1b2c3", phone), pc)):
            out, other = merge.combine(repeats.REL, *(x.encode() for x in (base, one, two)))
            self.assertIsNone(other)
            self.assertEqual([(r.key, r.text, r.remind, r.skip, r.checked) for r in repeats.parse(out.decode())][0], ("ra1b2c3", "House rent", None, {"2027-01-31"}, "2026-12-31"))
            self.assertIn("A word of mine", out.decode())
        out, _ = merge.combine(repeats.REL, base.encode(), pc.encode(), repeats.add(repeats.change(base, "ra1b2c3", lambda r: None), repeats.Repeat("rnew", "yearly", "2027-01-05", "Birthday")).encode())
        self.assertEqual([r.key for r in repeats.parse(out.decode())], ["r2x", "rnew"])  # deleted is deleted

    def testDeletedHereChangedThere(self):
        """The user's change is not lost with the deletion on the other computer; as with an item of a plan it stays."""
        base = repeats.START + RENT + "- weekly, 2026-12-30: Rubbish ^r2x\n\nA word of mine\n"
        gone, changed = repeats.change(base, "ra1b2c3", lambda r: None), base.replace("Pay the rent", "Pay the rent, 900 from now")
        for one, two in ((gone, changed), (changed, gone)):
            out, other = merge.combine(repeats.REL, *(x.encode() for x in (base, one, two)))
            self.assertIsNone(other)
            self.assertEqual(sorted(r.text for r in repeats.parse(out.decode())), ["Pay the rent, 900 from now", "Rubbish"])
            self.assertEqual(out.decode().count("A word of mine"), 1)


class TestPage(Base):
    def add(self, **more):
        return plans.ACTIONS["addRepeat"](self.store, {"key": "rabc", "text": "Rubbish", "every": "weekly", "day": "2026-12-29", "remind": None, **more})

    def testAdd(self):
        out = self.add(remind=1)
        self.assertEqual([i["text"] for i in out["days"][0]["items"]], ["Rubbish"])  # today is one of its days
        self.assertEqual([(r["key"], r["remind"], r["checked"]) for r in out["repeats"]], [("rabc", 1, "2026-12-29")])
        self.assertEqual(len(self.add()["repeats"]), 1)  # sent again
        out = self.add(key="rold", day="2026-12-15", every="monthly")
        out = self.add(key="rold", day="2026-12-15", every="monthly")  # a past first day the user chose: it is there, once; nothing in between
        self.assertEqual((len(self.plan("2026-12-15")), self.plan("2026-12-22")), (1, None))
        for bad in ({"key": "a b"}, {"key": None}, {"every": "daily"}, {"day": "2026-02-30"}, {"text": " "}, {"remind": -1}, {"remind": True}, {"remind": "7"}):
            with self.assertRaises(PanelError, msg=bad):
                self.add(**{"key": "rnew", **bad})
        with mock.patch.object(repeats, "MAX", 2), self.assertRaises(PanelError) as e:
            self.add(key="rnew")
        self.assertEqual(e.exception.code, "tooMany")

    def testChange(self):
        self.add(day="2026-12-30")
        out = plans.skipRepeat(self.store, {"key": "rabc", "day": "2027-01-06"})
        self.assertEqual(out["repeats"][0]["skip"], ["2027-01-06"])
        out = plans.editRepeat(self.store, {"key": "rabc", "text": "Bins", "every": "weekly", "day": "2026-12-30", "remind": 0})
        self.assertEqual([(r["text"], r["remind"], r["skip"]) for r in out["repeats"]], [("Bins", 0, ["2027-01-06"])])
        self.assertEqual(plans.skipRepeat(self.store, {"key": "rabc", "day": "2027-01-06", "on": False})["repeats"][0]["skip"], [])
        out = plans.editRepeat(self.store, {"key": "rabc", "text": "Bins", "every": "monthly", "day": "2026-12-29", "remind": None})
        self.assertEqual((out["repeats"][0]["every"], [i["text"] for i in out["days"][0]["items"]]), ("monthly", ["Bins"]))
        with self.assertRaises(PanelError):
            plans.skipRepeat(self.store, {"key": "gone", "day": "2027-01-06"})

    def testDeleteAndUndo(self):
        self.add(remind=15)
        out = plans.deleteRepeat(self.store, {"key": "rabc"})
        self.assertEqual((out["repeats"], len(out["days"][0]["items"])), ([], 1))  # today's one stays, it is in the plan
        found = trash.entries(self.brain)
        self.assertEqual([(x["id"], x["item"], x["day"]) for x in found], [(out["trashed"], "Rubbish", "2026-12-29")])
        self.assertEqual(trash.restoreOne(self.brain, out["trashed"]), repeats.REL)
        self.assertEqual([(r["key"], r["remind"], r["checked"]) for r in plans.data(self.store, {})["repeats"]], [("rabc", 15, "2026-12-29")])
        self.assertEqual(trash.entries(self.brain), [])

    def testAMonth(self):
        for day in ("2026-03-01", "2026-03-31", "2026-04-01"):
            (self.brain / f"plans/plan-{day}.md").write_text(f"# {day}\n\n## Plan\n- [x] {day}\n", encoding="utf-8")
        out = plans.data(self.store, {"month": "2026-03"})
        self.assertEqual([(d["day"], [i["text"] for i in d["items"]]) for d in out["days"]], [("2026-03-01", ["2026-03-01"]), ("2026-03-31", ["2026-03-31"])])
        for bad in ("2026-13", "../..", "2026-*"):
            with self.assertRaises(PanelError):
                plans.data(self.store, {"month": bad})


class TestNotices(Base):
    def look(self, day, hour=9):
        with mock.patch("notify.push.tell") as tell:
            notices.look(self.brain, datetime.combine(day, datetime.min.time()).replace(hour=hour))
        return [c.args[1:] for c in tell.call_args_list], [c.kwargs["op"] for c in tell.call_args_list]

    def testWhen(self):
        (self.brain / "plans/plan-2027-01-05.md").write_text("# x\n\n## Plan\n- [ ] Dentist\n  remind: 7 days before\n  bring the card\n- [x] Done\n  remind: 7 days before\n- [ ] Quiet\n- [ ] That day\n  remind: 0\n", encoding="utf-8")
        self.note("- yearly, 1999-01-05: Birthday ^rb1\n  - remind: 1 day before\n- weekly, 2027-01-05: Rubbish ^rb2\n  - remind: 0 days before\n")
        found = {d: self.look(date(2026, 12, 29) if d == 29 else date(2027, 1, d))[0] for d in (29, 4, 5)}
        self.assertEqual(found, {29: [("plan", "Dentist", "2027-01-05")], 4: [("plan", "Birthday", "2027-01-05")], 5: [("plan", "Rubbish", "2027-01-05"), ("plan", "That day", "2027-01-05")]})
        self.assertEqual([self.look(date(2026, 12, 29), h)[0] for h in (8, 12, 23)], [[], [], []])
        self.assertEqual(self.look(date(2026, 12, 29))[1], self.look(date(2026, 12, 29), 11)[1])  # the same one: told once
        repeats.bring(self.brain, date(2027, 1, 5))
        f = self.brain / "plans/plan-2027-01-05.md"
        f.write_text(f.read_text("utf-8").replace("[ ] Rubbish", "[x] Rubbish"), encoding="utf-8")
        self.assertEqual([x[1] for x in self.look(date(2027, 1, 5))[0]], ["That day"])

    def testDealtWithInThePlan(self):
        """A notice on the day itself, for one that comes again: ticked or deleted in the plan of that day, it says nothing more."""
        line, plan = "- weekly, 2027-01-05: Rubbish ^rb2\n  - remind: 0 days before\n", self.brain / "plans/plan-2027-01-05.md"
        for checked, items, told in (("2026-12-29", "", 1), ("2027-01-05", "- [ ] Rubbish\n", 1), ("2027-01-05", "- [x] Rubbish\n", 0), ("2027-01-05", "", 0)):
            plan.write_text(f"# x\n\n## Plan\n{items}", encoding="utf-8")
            self.note(f"{line}  - checked: {checked}\n")
            self.assertEqual(len(notices.due(self.brain, date(2027, 1, 5))), told, (checked, items))

    def testThePageKnowsWhetherItIsPossible(self):
        self.assertFalse(plans.data(self.store, {})["remind"])
        settings.put(self.brain, "features", {"notify": True})
        self.assertTrue(plans.data(self.store, {})["remind"])
