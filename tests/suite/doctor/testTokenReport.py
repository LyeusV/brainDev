"""brain doctor --tokenReport: static estimate per feature and real use from (synthetic) Claude session logs."""

import json
import os
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock
from tests import ready
from tests.helpers import run

from doctor import tokenReport  # noqa: E402

SECRET_NOTE = "myPrivateNoteText"


def entry(**kw) -> str:
    return json.dumps(kw) + "\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.brain = self.root / "brain"
        ready.brain(self.brain)
        self.links = self.root / "links.json"
        self.claude = self.root / "claudeConfig"
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.claude)})
        env.start()
        self.addCleanup(env.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def items(self, report):
        return {i["item"]: i for i in report["items"]}

    def log(self, folder: Path, name: str, lines: list[str], old: bool = False) -> Path:
        d = self.claude / "projects" / tokenReport.slug(folder)
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{name}.jsonl"
        f.write_text("".join(lines), encoding="utf-8")
        if old:
            os.utime(f, (0, 0))
        return f


class TestStatic(Base):

    def testFeaturesOfAFreshBrain(self):
        (self.brain / "memory" / "soul.md").write_text("# Soul\n- calm and short\n", encoding="utf-8")
        report = tokenReport.static(self.brain, datetime(2026, 12, 13, 9, 0), self.links)
        found = self.items(report)
        for name in ("context: header (time, notices)", "context: memory/soul.md", "AGENTS.md managed part",
                     "AGENTS.md user block", "CLAUDE.md", "skill list: brain-doctor", "skill body: brain-doctor"):
            self.assertIn(name, found)
        self.assertEqual(found["skill body: brain-doctor"]["loads"], "onUse")
        self.assertEqual(found["CLAUDE.md"]["chars"], len((self.brain / "CLAUDE.md").read_text(encoding="utf-8")))
        listed = found["skill list: brain-doctor"]["chars"]
        self.assertLess(listed, found["skill body: brain-doctor"]["chars"])
        self.assertGreater(listed, 50)
        self.assertEqual(found["CLAUDE.md"]["tokens"], -(-found["CLAUDE.md"]["chars"] // tokenReport.CHARS_PER_TOKEN))
        start = [i for i in report["items"] if i["loads"] == "start"]
        self.assertEqual(report["sessionStart"]["chars"], sum(i["chars"] for i in start))
        largest = [i["item"] for i in report["items"] if i.get("largest")]
        self.assertEqual(len(largest), tokenReport.LARGEST)
        self.assertIn("AGENTS.md managed part", largest)
        self.assertIn("Stop reminder (at most once per session, no card)", found)
        self.assertEqual(set(report["clients"]), {"claude", "codex", "antigravity"})

    def testUserBlockTrimmingAndLinkedFolder(self):
        agents = self.brain / "AGENTS.md"
        text = agents.read_text(encoding="utf-8")
        agents.write_text(text.replace("<!-- user rules end -->", "- " + "x" * 500 + "\n<!-- user rules end -->"),
                          encoding="utf-8")
        rules = "# Rules\n" + "".join(f"- rule {i} " + "y" * 200 + "\n" for i in range(60))
        (self.brain / "memory" / "rules.md").write_text(rules, encoding="utf-8")
        project = self.root / "app"
        project.mkdir()
        self.links.write_text(json.dumps({str(project): {"brain": str(self.brain), "name": "app"}}), encoding="utf-8")
        found = self.items(tokenReport.static(self.brain, datetime(2026, 12, 13, 9, 0), self.links))
        self.assertGreater(found["AGENTS.md user block"]["chars"], 500)
        self.assertTrue(found["context: memory/rules.md"]["trimmed"])
        self.assertEqual(found["linked app: session start context"]["loads"], "linked")


class TestReal(Base):

    def session(self, sid: str, cwd: Path | None = None) -> list[str]:
        brainAgents = str(self.brain / "AGENTS.md")
        usage = {"input_tokens": 2, "cache_creation_input_tokens": 20000, "cache_read_input_tokens": 8000,
                 "output_tokens": 50}
        return [
            "not json\n",
            "[1, 2]\n",
            entry(type="attachment", timestamp="2026-12-12T10:00:00Z", cwd=str(cwd or self.brain), attachment={
                "type": "hook_success", "hookEvent": "SessionStart", "command": 'python -I "x/.brain/hooks/sessionStart.py"',
                "content": SECRET_NOTE + "c" * 783}),
            entry(type="attachment", attachment={"type": "instructions", "files": [
                {"path": brainAgents, "content": "a" * 4000}, {"path": "C:/Users/u/.claude/CLAUDE.md", "content": "g" * 999}]}),
            entry(type="attachment", attachment={"type": "skill_listing", "content":
                "- brain-doctor: " + "d" * 84 + "\n- otherSkill: " + "o" * 500}),
            entry(type="assistant", message={"id": "m1", "usage": usage}),
            entry(type="assistant", message={"id": "m1", "usage": usage}),  # same message, second content block
            entry(type="assistant", message={"id": "m2", "usage": {**usage, "cache_creation_input_tokens": 100,
                                                                     "cache_read_input_tokens": 28000}}),
            entry(type="attachment", attachment={"type": "hook_blocking_error", "hookEvent": "Stop", "blockingError": {
                "blockingError": "brain: this session did meaningful work but ..."}}),
            entry(type="cost-state", totalCostUSD=0.25),
        ]

    def testNumbersFromALog(self):
        self.log(self.brain, "aaaaaaaa-1111", self.session("a"))
        self.log(self.brain, "bbbbbbbb-2222", self.session("b"), old=True)  # outside --days
        self.log(self.root / "elsewhere", "cccccccc-3333", self.session("c", self.root / "elsewhere"))  # another folder
        rl = tokenReport.real(self.brain, 30, date(2026, 12, 13), self.links)
        self.assertEqual(len(rl["sessions"]), 1)
        s = rl["sessions"][0]
        self.assertEqual((s["session"], s["date"], s["calls"]), ("aaaaaaaa", "2026-12-12", 2))
        self.assertEqual((s["input"], s["cacheWrite"], s["cacheRead"], s["output"]), (4, 20100, 36000, 100))
        self.assertEqual(s["firstInput"], 28002)
        self.assertEqual(s["brainChars"], 800 + 4000 + 101)  # hook, brain AGENTS.md, brain skill line + newline (not the others)
        self.assertEqual(s["brainTokens"], 1226)
        self.assertEqual((s["reminders"], s["cost"]), (1, 0.25))
        self.assertEqual(rl["skippedLines"], 2)
        self.assertEqual(rl["average"]["cacheWrite"], 20100)

    def testLinkedFolderLogsAndNoText(self):
        project = self.root / "app"
        project.mkdir()
        self.links.write_text(json.dumps({str(project): {"brain": str(self.brain), "name": "app"}}), encoding="utf-8")
        self.log(project, "dddddddd-4444", self.session("d", project))
        report = {"brain": str(self.brain), "static": tokenReport.static(self.brain, linksFile=self.links),
                  "real": tokenReport.real(self.brain, linksFile=self.links)}
        self.assertEqual(len(report["real"]["sessions"]), 1)
        out = "\n".join(tokenReport.text(report))
        self.assertNotIn(SECRET_NOTE, out)
        self.assertIn("dddddddd", out)
        self.assertIn("skipped 2 log lines", out)

    def testNoLogsAndUnknownFormat(self):
        rl = tokenReport.real(self.brain, linksFile=self.links)
        self.assertEqual(rl["sessions"], [])
        self.log(self.brain, "eeeeeeee", [entry(type="user", cwd=str(self.brain)),
                                         entry(type="assistant", message={"id": "x", "usage": "weird"}),
                                         entry(type="assistant", message={"id": "y", "usage": {"input_tokens": "1"}})])
        rl = tokenReport.real(self.brain, linksFile=self.links)
        self.assertEqual(rl["sessions"][0]["input"], 0)  # wrong type: counted as 0, no crash

    def testCli(self):
        self.log(self.brain, "ffffffff", self.session("f"))
        r = run("doctor", "--tokenReport", "--brain", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Session start, Claude in the brain: ~", r.stdout)
        self.assertIn("<- largest", r.stdout)
        self.assertIn("ffffffff", r.stdout)
        self.assertNotIn(SECRET_NOTE, r.stdout)
        r = run("doctor", "--tokenReport", "--json", "--days", "1", "--brain", str(self.brain))
        data = json.loads(r.stdout)
        self.assertEqual(data["charsPerToken"], tokenReport.CHARS_PER_TOKEN)
        self.assertEqual(data["real"]["days"], 1)


    # ---- review 4 ----

    def testOnlyLogsOfTheseFolders(self):  # risk 24: slug collisions are checked by the cwd inside the log
        self.log(self.brain, "aaaaaaaa", self.session("a"))
        self.log(self.brain, "bbbbbbbb", self.session("b", self.root / "brain_"))  # same slug, other folder
        self.log(self.brain, "cccccccc", [entry(type="assistant", message={"id": "x", "usage": {"input_tokens": 1}})])
        rl = tokenReport.real(self.brain, 30, date(2026, 12, 13), self.links)
        self.assertEqual([s["session"] for s in rl["sessions"]], ["aaaaaaaa"])

    def testBrainPathIsAFolderPrefix(self):  # risk 25
        lines = self.session("a")
        lines.insert(3, entry(type="attachment", attachment={"type": "instructions", "files": [
            {"path": str(self.root / "brainArchive" / "CLAUDE.md"), "content": "z" * 7000}]}))
        self.log(self.brain, "aaaaaaaa", lines)
        s = tokenReport.real(self.brain, 30, date(2026, 12, 13), self.links)["sessions"][0]
        self.assertEqual(s["brainChars"], 800 + 4000 + 101)

    def testOnlyTheFirstStartCounts(self):  # risk 26, nit 27
        lines = self.session("a")
        lines.append(entry(type="attachment", attachment={"type": "hook_success", "hookEvent": "SessionStart",
                                                          "command": 'python -I "x/.brain/hooks/sessionStart.py"',
                                                          "content": "r" * 900}))  # compact / resume later
        lines.insert(3, entry(type="attachment", attachment={"type": "hook_success", "hookEvent": "SessionStart",
                                                             "content": "n" * 500}))  # no command: not brain's
        self.log(self.brain, "aaaaaaaa", lines)
        s = tokenReport.real(self.brain, 30, date(2026, 12, 13), self.links)["sessions"][0]
        self.assertEqual(s["brainChars"], 800 + 4000 + 101)

    def testBrokenLinksFileNoCrash(self):  # bug 3
        for text in ("{bad", "[1, 2]", json.dumps({"x": {"brain": 123}}), json.dumps({"x": [1]})):
            self.links.write_text(text, encoding="utf-8")
            self.assertEqual(tokenReport.links(self.brain, self.links), {}, text)
            tokenReport.real(self.brain, linksFile=self.links)
            tokenReport.static(self.brain, linksFile=self.links)

    def testDaysValidated(self):  # nit 28
        r = run("doctor", "--tokenReport", "--days", "0", "--brain", str(self.brain))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--days must be 1 or more", r.stderr)
        r = run("doctor", "--days", "3", "--brain", str(self.brain))
        self.assertIn("--days is used only with --tokenReport", r.stderr)

if __name__ == "__main__":
    unittest.main()
