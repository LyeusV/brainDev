import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tests import helpers  # noqa: F401

from memory import cardReminder  # noqa: E402


def entry(kind, content, ts="2026-01-01T00:00:00.000Z"):
    return json.dumps({"type": kind, "timestamp": ts, "message": {"content": content}})


class TestCardReminder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.card = root / "lastSession.md"
        self.card.write_text("cards")
        os.utime(self.card, (0, 0))  # old card
        cardReminder.CARD_FILE = self.card
        self.transcript = root / "t.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def data(self, lines, **extra):
        self.transcript.write_text("\n".join(lines), encoding="utf-8")
        return {"session_id": "s1", "transcript_path": str(self.transcript), **extra}

    def editSession(self):
        return [entry("user", "fix it"),
                entry("assistant", [{"type": "text", "text": "w" * cardReminder.MIN_WORK_CHARS},
                                    {"type": "tool_use", "name": "Edit", "input": {}}])]

    def testRemindsAfterEdit(self):
        self.assertTrue(cardReminder.shouldRemind(self.data(self.editSession())))

    def testQuietForShortChat(self):
        lines = [entry("user", "hi"), entry("assistant", [{"type": "text", "text": "hello"}])]
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))

    def testRemindsAfterLongChat(self):
        lines = [entry("user", f"q{i}") for i in range(cardReminder.MIN_PROMPTS)]
        lines.append(entry("assistant", [{"type": "text", "text": "a" * cardReminder.MIN_WORK_CHARS}]))
        self.assertTrue(cardReminder.shouldRemind(self.data(lines)))

    def testQuietWhenCardWritten(self):
        os.utime(self.card, (time.time(), time.time()))
        self.assertFalse(cardReminder.shouldRemind(self.data(self.editSession())))

    def testOncePerSession(self):
        lines = self.editSession() + [entry("user", "Stop hook feedback:\n" + cardReminder.reason())]
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))

    def testHookFeedbackIsNotAPrompt(self):
        lines = [entry("user", f"q{i}") for i in range(cardReminder.MIN_PROMPTS - 1)]
        lines.append(entry("user", "Stop hook feedback:\nother hook"))
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))

    def testTempFilesAreNoBrainChange(self):
        brain = Path(self.tmp.name) / "b"
        (brain / "daily").mkdir(parents=True)
        start = time.time() - 10
        (brain / "daily" / ".bt1234abcd.tmp").write_text("left over")
        self.assertFalse(cardReminder.brainChangedSince(brain, start))
        (brain / "daily" / "2026-12-13.md").write_text("note")
        self.assertTrue(cardReminder.brainChangedSince(brain, start))

    def testSessionCardDecidesNotFileTime(self):  # review 3 bug 3: another write of the file is no card
        sid = "0123abcd-1111-2222-3333-444455556666"
        data = {**self.data(self.editSession()), "session_id": sid}
        os.utime(self.card, (time.time(), time.time()))  # archive or another session rewrote the file
        self.assertTrue(cardReminder.shouldRemind(data))
        self.card.write_text("# Last Sessions\n\n## 2026-12-13 10:00 · fix · 0123abcd\n- x\n", encoding="utf-8")
        os.utime(self.card, (0, 0))
        self.assertFalse(cardReminder.shouldRemind(data))

    def testStateReminderSurvivesArchiveAtStart(self):  # review 3 bug 3 (Codex / Antigravity)
        root = Path(self.tmp.name)
        brain = root / "brain"
        (brain / "memory").mkdir(parents=True)
        card = brain / "memory" / "lastSession.md"
        card.write_text("# Last Sessions\n", encoding="utf-8")
        saved = (cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = brain, card, root / "state"
        try:
            data = {"session_id": "abcdef01-2222-3333-4444-555566667777"}
            cardReminder.markStart("codex", data)
            card.write_text("# Last Sessions\n\n## 2026-12-13 09:00 · other · 99999999\n- y\n", encoding="utf-8")
            note = brain / "note.md"
            note.write_text("work", encoding="utf-8")
            later = time.time() + 5
            os.utime(note, (later, later))
            os.utime(card, (later, later))
            self.assertTrue(cardReminder.shouldRemindState("codex", data))
            self.assertFalse(cardReminder.shouldRemindState("codex", data))  # once
        finally:
            cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = saved

    def testStateQuietWithOwnCard(self):
        root = Path(self.tmp.name)
        brain = root / "brain2"
        (brain / "memory").mkdir(parents=True)
        card = brain / "memory" / "lastSession.md"
        card.write_text("# Last Sessions\n", encoding="utf-8")
        saved = (cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = brain, card, root / "state2"
        try:
            data = {"conversationId": "fedcba98-0000"}
            cardReminder.markStart("antigravity", data)
            note = brain / "note.md"
            note.write_text("work", encoding="utf-8")
            later = time.time() + 5
            os.utime(note, (later, later))
            card.write_text("# Last Sessions\n\n## 2026-12-13 09:00 · mine · fedcba98 [keep]\n- y\n", encoding="utf-8")
            self.assertFalse(cardReminder.shouldRemindState("antigravity", data))
        finally:
            cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = saved

    # ---- review 4 ----

    def testOnlyHookEntriesCountAsReminded(self):  # nit 20
        read = json.dumps({"type": "user", "message": {"content": [
            {"type": "tool_result", "content": "MARK = \"" + cardReminder.MARK + "\""}]}})
        quote = entry("user", "why did you say: " + cardReminder.MARK + "?")
        said = entry("assistant", [{"type": "text", "text": cardReminder.MARK}])
        self.assertTrue(cardReminder.shouldRemind(self.data(self.editSession() + [read, quote, said])))
        hook = json.dumps({"type": "attachment", "attachment": {"type": "hook_blocking_error", "hookEvent": "Stop",
                                                                "blockingError": cardReminder.reason()}})
        self.assertFalse(cardReminder.shouldRemind(self.data(self.editSession() + [hook])))

    def testPromptStartingWithAngleBracketCounts(self):  # nit 21
        lines = [entry("user", f"<div>q{i}</div>") for i in range(cardReminder.MIN_PROMPTS)]
        lines.append(entry("assistant", [{"type": "text", "text": "a" * cardReminder.MIN_WORK_CHARS}]))
        self.assertTrue(cardReminder.shouldRemind(self.data(lines)))
        lines = [entry("user", f"<task-notification>{i}</task-notification>") for i in range(cardReminder.MIN_PROMPTS)]
        lines.append(entry("assistant", [{"type": "text", "text": "a" * cardReminder.MIN_WORK_CHARS}]))
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))

    def testStateRemindsForWorkInLinkedFolder(self):  # risk 19
        root = Path(self.tmp.name)
        brain, project = root / "brain3", root / "app"
        (brain / "memory").mkdir(parents=True)
        (project / "node_modules").mkdir(parents=True)
        card = brain / "memory" / "lastSession.md"
        card.write_text("# Last Sessions\n", encoding="utf-8")
        saved = (cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = brain, card, root / "state3"
        try:
            data = {"session_id": "11112222-aaaa", "cwd": str(project)}
            cardReminder.markStart("codex", data)
            later = time.time() + 5
            dep = project / "node_modules" / "x.js"
            dep.write_text("installed")
            os.utime(dep, (later, later))
            self.assertFalse(cardReminder.shouldRemindState("codex", data))  # node_modules is no work
            code = project / "main.py"
            code.write_text("work")
            os.utime(code, (later, later))
            self.assertTrue(cardReminder.shouldRemindState("codex", data))
        finally:
            cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = saved

    def testQuietWhenHookActive(self):
        data = self.data(self.editSession(), stop_hook_active=True)
        self.assertFalse(cardReminder.shouldRemind(data))

    def testQuietForShortWork(self):  # an edit with almost no output is no real work
        lines = [entry("user", "fix typo"), entry("assistant", [{"type": "text", "text": "done"},
                                                                {"type": "tool_use", "name": "Edit", "input": {"a": "b"}}])]
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))
        lines.append(entry("assistant", [{"type": "tool_use", "name": "Write", "input": {"content": "c" * 300}}]))
        self.assertTrue(cardReminder.shouldRemind(self.data(lines)))  # tool input counts as work

    def testHarnessMessagesAreNotPrompts(self):
        work = entry("assistant", [{"type": "text", "text": "a" * cardReminder.MIN_WORK_CHARS}])
        fake = ["<task-notification>agent done</task-notification>", "  <system-reminder>x</system-reminder>",
                "<command-name>/clear</command-name>", "Caveat: the messages below were generated",
                "[Request interrupted by user]", "This session is being continued from a previous conversation."]
        lines = [entry("user", f"q{i}") for i in range(cardReminder.MIN_PROMPTS - 1)] + [work]
        lines += [entry("user", text) for text in fake]
        lines += [json.dumps({"type": "user", "isMeta": True, "message": {"content": "meta"}}),
                  json.dumps({"type": "user", "isCompactSummary": True, "message": {"content": "summary"}}),
                  json.dumps({"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}})]
        self.assertFalse(cardReminder.shouldRemind(self.data(lines)))
        lines.append(json.dumps({"type": "user", "message": {"content": [{"type": "text", "text": "look"},
                                                                          {"type": "image"}]}}))
        self.assertTrue(cardReminder.shouldRemind(self.data(lines)))  # a prompt with a pasted image counts

    def testWrongShapesNeverCrash(self):
        for extra in [{"transcript_path": 5}, {"transcript_path": ["x"]}, {"transcript_path": ""},
                      {"transcript_path": str(Path(self.tmp.name))}]:
            self.assertFalse(cardReminder.shouldRemind({"session_id": "s1", **extra}), extra)
        lines = ["5", "[]", "null", '"text"', '{"type": "user", "message": 5}', '{"timestamp": 5}',
                 '{"timestamp": "not a date"}', '{"type": "assistant", "message": {"content": 5}}',
                 '{"type": "assistant", "message": {"content": [5, {"type": "tool_use", "name": 7}]}}',
                 "[" * 100000] + self.editSession()
        self.assertTrue(cardReminder.shouldRemind(self.data(lines)))
        self.transcript.write_bytes(b"\xff\xfe broken \x00\n" + "\n".join(self.editSession()).encode())
        self.assertTrue(cardReminder.shouldRemind({"session_id": "s1", "transcript_path": str(self.transcript)}))
        for sid in [5, None, ["a"], {"x": 1}, True, "a" * 5000, "../../x"]:
            self.assertLessEqual(len(cardReminder.sessionId("codex", {"session_id": sid})), cardReminder.SID_MAX)
            self.assertNotIn("/", cardReminder.sessionId("codex", {"session_id": sid}))

    def testStateFileWrongShapes(self):
        saved = cardReminder.STATE_DIR
        cardReminder.STATE_DIR = Path(self.tmp.name) / "state"
        try:
            data = {"session_id": "abcd1234"}
            cardReminder.STATE_DIR.mkdir()
            for text in ["[]", "5", "{", '{"start": "x"}', '{"start": true}', '{"reminded": false}', ""]:
                cardReminder.statePath("codex", data).write_text(text, encoding="utf-8")
                self.assertFalse(cardReminder.shouldRemindState("codex", data), text)
        finally:
            cardReminder.STATE_DIR = saved

    # ---- 6.3 ----

    def useBrain(self, name):
        root = Path(self.tmp.name)
        brain = root / name
        (brain / "memory").mkdir(parents=True)
        card = brain / "memory" / "lastSession.md"
        card.write_text("# Last Sessions\n", encoding="utf-8")
        saved = (cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR)
        cardReminder.BRAIN, cardReminder.CARD_FILE, cardReminder.STATE_DIR = brain, card, root / f"state{name}"
        self.addCleanup(lambda: setattr(cardReminder, "BRAIN", saved[0]) or setattr(cardReminder, "CARD_FILE", saved[1])
                        or setattr(cardReminder, "STATE_DIR", saved[2]))
        return brain

    def touch(self, path, text="x"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        later = time.time() + 5
        os.utime(path, (later, later))

    def bashSession(self, command="python - <<EOF ... EOF"):
        return [entry("user", "save this"),
                entry("assistant", [{"type": "text", "text": "w" * cardReminder.MIN_WORK_CHARS},
                                    {"type": "tool_use", "name": "Bash", "input": {"command": command}}])]

    def testBashWriteIsSeen(self):  # problem 1: a note written by a script, no Write/Edit in the transcript
        brain = self.useBrain("bashBrain")
        data = self.data(self.bashSession(), session_id="b0b0b0b0-1111")
        cardReminder.markStart("claude", data)
        self.assertFalse(cardReminder.shouldRemind(data))  # nothing changed yet
        self.touch(brain / "memory" / "threads.md")
        self.assertTrue(cardReminder.shouldRemind(data))

    def testBashWriteWithoutStateUsesTranscriptStart(self):  # an older deploy recorded no start for Claude
        brain = self.useBrain("bashBrain2")
        lines = self.bashSession()
        lines[0] = entry("user", "save this", ts="2020-01-01T00:00:00.000Z")
        self.touch(brain / "knowledge" / "fts.md")
        self.assertTrue(cardReminder.shouldRemind(self.data(lines, session_id="c0c0c0c0")))

    def testIgnoredFoldersAreNoWork(self):  # problem 1 and 2: plans, inbox, trash, private, .brain, the card
        brain = self.useBrain("quietBrain")
        data = self.data(self.bashSession(), session_id="d0d0d0d0")
        cardReminder.markStart("claude", data)
        for rel in ("plans/2026-12-13.md", "inbox/idea.md", "trash/old.md", "private/key.md", ".brain/log.txt",
                    "memory/lastSession.md"):
            self.touch(brain / rel)
        self.assertFalse(cardReminder.shouldRemind(data))
        self.assertFalse(cardReminder.brainChangedSince(brain, time.time() - 60, cardReminder.NO_WORK))

    def testPlanOnlyEditsAreNoWork(self):  # problem 2: s04, s06b
        brain = self.useBrain("planBrain")
        def session(*paths):
            return [entry("user", "plan my day"),
                    entry("assistant", [{"type": "text", "text": "w" * cardReminder.MIN_WORK_CHARS}]
                          + [{"type": "tool_use", "name": "Write", "input": {"file_path": p}} for p in paths])]
        plan = str(brain / "plans" / "2026-12-13.md")
        self.assertFalse(cardReminder.shouldRemind(self.data(session(plan, "inbox/idea.md"), cwd=str(brain), session_id="e0e0e0e0")))
        self.assertTrue(cardReminder.shouldRemind(self.data(session(plan, str(brain / "memory" / "rules.md")), session_id="e0e0e0e0")))
        self.assertTrue(cardReminder.shouldRemind(self.data(session(str(Path(self.tmp.name) / "app" / "main.py")), session_id="e0e0e0e0")))
        self.assertTrue(cardReminder.isWork(None))  # unknown target: assume work
        self.assertFalse(cardReminder.isWork(str(brain / "memory" / "lastSession.md")))

    # ---- review 6 ----

    def toolSession(self, *tools, ts="2026-01-01T00:00:00.000Z"):
        return [entry("user", "look at this", ts=ts),
                entry("assistant", [{"type": "text", "text": "w" * cardReminder.MIN_WORK_CHARS}]
                      + [{"type": "tool_use", "name": n, "input": i} for n, i in tools], ts=ts)]

    def testReadOnlySessionIgnoresForeignChanges(self):  # risk 1: Read/Grep cannot write, no walk
        brain = self.useBrain("readBrain")
        data = self.data(self.toolSession(("Read", {"file_path": "x.md"}), ("Grep", {}), ("WebFetch", {})),
                         session_id="f0f0f0f0")
        cardReminder.markStart("claude", data)
        self.touch(brain / "knowledge" / "x.md")  # another session or Obsidian
        self.assertFalse(cardReminder.shouldRemind(data))
        for tool in ("Bash", "PowerShell", "Agent", "Task", "mcp__fs__write_file"):
            self.assertTrue(cardReminder.shouldRemind(self.data(self.toolSession((tool, {})), session_id="f0f0f0f0")),
                            tool)

    def testArchiveWritesAreNoWork(self):  # risk 2: another session's start archives cards into diary/ and threads
        brain = self.useBrain("archiveBrain")
        data = self.data(self.bashSession(), session_id="a1a1a1a1")
        cardReminder.markStart("claude", data)
        diary, threads = brain / "diary" / "2026-12-12.md", brain / "memory" / "threads.md"
        self.touch(diary)
        self.touch(threads)
        cardReminder.recordWrites([diary, threads])
        self.assertFalse(cardReminder.shouldRemind(data))
        self.touch(threads, "edited by this session")
        later = time.time() + 9
        os.utime(threads, (later, later))
        self.assertTrue(cardReminder.shouldRemind(data))

    def testCardCheckedBeforeWalk(self):  # nit 4: no walk once the card is written
        brain = self.useBrain("cheapBrain")
        cardReminder.CARD_FILE.write_text("## 2026-12-13 10:00 · x · a2a2a2a2\n", encoding="utf-8")
        self.touch(brain / "knowledge" / "x.md")
        saved = cardReminder.brainChangedSince
        cardReminder.brainChangedSince = lambda *a: self.fail("walked although the card is written")
        try:
            self.assertFalse(cardReminder.shouldRemind(self.data(self.bashSession(), session_id="a2a2a2a2")))
        finally:
            cardReminder.brainChangedSince = saved

    def testWalkCapIsUnknown(self):  # risk 3: over WALK_MAX the walk says unknown; Claude asks the command texts
        brain = self.useBrain("bigBrain")
        for i in range(5):
            (brain / "resources" / f"n{i}.md").parent.mkdir(parents=True, exist_ok=True)
            (brain / "resources" / f"n{i}.md").write_text("old", encoding="utf-8")
            os.utime(brain / "resources" / f"n{i}.md", (0, 0))
        saved = cardReminder.WALK_MAX
        cardReminder.WALK_MAX = 3
        try:
            self.assertIsNone(cardReminder.brainChangedSince(brain, time.time()))
            quiet = self.data(self.toolSession(("Bash", {"command": "ls resources"})), session_id="a3a3a3a3",
                              cwd=str(brain))
            self.assertFalse(cardReminder.shouldRemind(quiet))
            loud = self.data(self.toolSession(("Bash", {"command": "echo hi > knowledge/k.md"})),
                             session_id="a3a3a3a3", cwd=str(brain))
            self.assertTrue(cardReminder.shouldRemind(loud))
            self.assertFalse(cardReminder.filesChanged(time.time()))  # Codex: unknown is no reminder
        finally:
            cardReminder.WALK_MAX = saved

    def testLinkedProjectBuildOutputIsNoWork(self):  # risk 5
        brain = self.useBrain("linkBrain")
        project = Path(self.tmp.name) / "app"
        (project / "src").mkdir(parents=True)
        data = self.data(self.toolSession(("Bash", {"command": "npm test"})), session_id="a4a4a4a4", cwd=str(project))
        cardReminder.markStart("claude", data)
        self.assertEqual(cardReminder.readState("claude", data).get("cwd"), str(project.resolve()))
        for rel in ("dist/app.js", "build/x.o", "target/x", "coverage/lcov.info", "src/main.py"):
            self.touch(project / rel)
        self.assertFalse(cardReminder.shouldRemind(data))  # Claude: only brain files count for a script
        since = time.time() - 60
        self.assertTrue(cardReminder.filesChanged(since, str(project)))  # Codex: its source file counts
        (project / "src" / "main.py").unlink()
        self.assertFalse(cardReminder.filesChanged(since, str(project)))  # build output alone does not
        self.touch(brain / "knowledge" / "k.md")
        self.assertTrue(cardReminder.shouldRemind(data))

    def testResumedSessionCountsFromResume(self):  # nit 6: claude --resume keeps the old session id
        brain = self.useBrain("resumeBrain")
        now = time.time()
        iso = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat().replace("+00:00", "Z")  # noqa: E731
        lines = (self.toolSession(("Read", {}), ts=iso(now - 10 * 3600))
                 + self.toolSession(("Bash", {"command": "python x.py"}), ts=iso(now - 3600)))
        data = self.data(lines, session_id="a5a5a5a5")
        note = brain / "knowledge" / "k.md"
        note.parent.mkdir(parents=True)
        note.write_text("x", encoding="utf-8")
        os.utime(note, (now - 5 * 3600, now - 5 * 3600))  # changed in the pause: another session's work
        self.assertFalse(cardReminder.shouldRemind(data))
        os.utime(note, (now - 1800, now - 1800))
        self.assertTrue(cardReminder.shouldRemind(data))

    def testReasonIsShort(self):
        text = cardReminder.reason("ab12cd34")
        self.assertLess(len(text) - len(cardReminder.CARD_FILE.as_posix()), 250)
        self.assertIn(cardReminder.MARK, text)


class TestArchiveBeforeStart(unittest.TestCase):
    """review 3 bug 3, end to end: the archive at session start must not count as "card written"."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.brain = Path(self.tmp.name) / "brain"
        r = helpers.run("init", str(self.brain))
        self.assertEqual(r.returncode, 0, r.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def hook(self, name, sid):
        env = {**os.environ, "BRAIN_HOOK_RAISE": "1"}
        return subprocess.run([sys.executable, "-I", str(self.brain / ".brain" / "hooks" / name), "--agent", "codex"],
                              input=json.dumps({"session_id": sid}), capture_output=True, text=True, encoding="utf-8",
                              env=env, cwd=self.brain)

    def testFirstSessionOfDayStillReminded(self):
        for day, topic, sid in (("01", "old", "11111111"), ("02", "older day kept", "22222222"), ("03", "last day", "33333333")):
            (self.brain / "lastSessions" / f"2020-01-{day}-1000-codex-{sid}.md").write_text(
                f"## 2020-01-{day} 10:00 · {topic} · {sid}\n- x\n", encoding="utf-8")
        sid = "4444aaaa-0000-0000-0000-000000000000"
        r = self.hook("sessionStart.py", sid)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue((self.brain / "diary" / "2020-01-01.md").is_file())  # the archive ran
        self.assertEqual(self.hook("stop.py", sid).stdout.strip(), "")  # no work yet: no reminder
        later = time.time() + 5
        for rel in ("inbox/idea.md", "plans/2026-12-13.md"):  # a loose idea or a plan alone: no card (6.3 problem 2)
            note = self.brain / rel
            note.write_text("idea", encoding="utf-8")
            os.utime(note, (later, later))
        self.assertEqual(self.hook("stop.py", sid).stdout.strip(), "")
        note = self.brain / "knowledge" / "idea.md"
        note.write_text("idea", encoding="utf-8")
        os.utime(note, (later, later))
        self.assertIn('"decision": "block"', self.hook("stop.py", sid).stdout)


    def testOtherSessionsArchiveIsNoWork(self):  # review 6 risk 2, end to end; compact does not archive
        data = Path(self.tmp.name) / "data"
        def hook(name, payload):
            env = {**os.environ, "BRAIN_HOOK_RAISE": "1", "LOCALAPPDATA": str(data)}
            env.pop("BRAIN_SKIP", None)
            return subprocess.run([sys.executable, "-I", str(self.brain / ".brain" / "hooks" / name), "--agent", "codex"],
                                  input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8",
                                  env=env, cwd=self.brain)
        a = "5555aaaa-0000"
        self.assertEqual(hook("sessionStart.py", {"session_id": a}).returncode, 0)
        state = data / "brain" / "sessions" / f"codex-{a}.json"
        old = json.loads(state.read_text(encoding="utf-8"))
        state.write_text(json.dumps({**old, "start": old["start"] - 100}), encoding="utf-8")  # A started earlier
        (self.brain / "lastSessions" / "2020-01-01-1000-codex-11111111.md").write_text(
            "## 2020-01-01 10:00 · old · 11111111\n- x\n**Open:** finish it\n", encoding="utf-8")
        (self.brain / "lastSessions" / "2020-01-03-1000-codex-33333333.md").write_text(
            "## 2020-01-03 10:00 · last day · 33333333\n- z\n", encoding="utf-8")
        r = hook("sessionStart.py", {"session_id": "6666bbbb-0000", "source": "compact"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse((self.brain / "diary" / "2020-01-01.md").is_file())  # compact: no archive
        self.assertEqual(hook("sessionStart.py", {"session_id": "6666bbbb-0000", "source": "startup"}).returncode, 0)
        self.assertTrue((self.brain / "diary" / "2020-01-01.md").is_file())  # session B's start archived
        self.assertEqual(hook("stop.py", {"session_id": a}).stdout.strip(), "")  # A did nothing itself



if __name__ == "__main__":
    unittest.main()
