"""Random days on two synced machines: agent sessions and undo, the web page, tasks, session cards, the links pass, trash, files held
open by a program, sync turns that are killed midway, get no answer to their push or meet other work. At the end both machines must hold the same, and
every word anybody wrote must still be somewhere (in its note or in trash/)."""

import contextlib
import io
import random
import re
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock

from tests.fuzz.common import Folder, files, two, write

from core import fsUtil, lock, names
from links import auto
from memory import cards
from sync import git, hooks, sync, tree
from tasks import planItems, tasks
from trash import trash
from undo import journal
from web.panels import notes as notesPanel, plans as plansPanel, tasks as tasksPanel, trash as trashPanel
from web.panels.base import PanelError
from web.store import Store

STEPS = 60
TOPICS = ["kernel compiler linker assembler register scheduler", "tomato garden soil compost seeds watering",
          "invoice tax payroll ledger budget audit"]
WEIGHTS = {"turn": 14, "late": 4, "kill": 4, "noAnswer": 4, "session": 8, "undo": 6, "undoForce": 3, "webSave": 6, "planAdd": 5, "planTick": 5, "planMove": 3,
           "planNote": 3, "planDelete": 2, "planEdit": 3, "taskAdd": 2, "taskProject": 3, "taskStatus": 3, "taskNotes": 2, "taskTrash": 1,
           "trash": 2, "restore": 3, "empty": 1, "links": 4, "card": 3, "archive": 4, "folder": 1, "held": 4}
MEANWHILE = ["webSave", "planTick", "planAdd", "planMove", "taskStatus", "undo", "archive"]  # while a sync turn merges
REFUSED = (PanelError, tasks.TaskError, trash.TrashError, lock.Busy, fsUtil.Changed)
ALL = ("plans", "diary", "memory", "projects", "knowledge", "notes", "tasks", "archive")


class Killed(BaseException):
    """The process ends here."""


def day(n: int) -> str:
    return f"{date.today() + timedelta(days=n):%Y-%m-%d}"


class Days:
    def __init__(self, folder: Path, seed: int):
        self.r, self.seed, self.n, self.log, self.words, self.held_ = random.Random(seed), seed, 0, [], {}, set()
        notes = {names.dayRel("plans", day(0)): f"# {day(0)}\n\n## Plan\n- [ ] milk\n- [ ] report\n  - [ ] intro\n  - [ ] end\n- [x] walk\n\n## Notes\none line\n",
                 names.dayRel("diary", day(0)): f"# {day(0)}\n\nUp early, {TOPICS[0]}.\n",
                 "memory/threads.md": "# Open Threads\n\n## Closed\n", "memory/rules.md": "# Rules\n- one\n- two\n"}
        for p in ("app", "shop", "house"):
            notes[f"projects/{p}/{p}.md"] = f"# {p}\n\n{self.r.choice(TOPICS)} {p}\n\n## Decisions\n"
        for i in range(12):
            notes[f"knowledge/k{i}.md"] = f"# k{i}\n\n{TOPICS[i % 3]} {TOPICS[i % 3]}\n" \
                + "".join(f"part {i} {j} {self.r.choice(TOPICS)}\n\n" for j in range(5))
        self.machines = two(folder, notes)

    def word(self, where: str) -> str:
        """A new word of its own: it must never get lost."""
        self.n += 1
        w = f"T{self.seed}x{self.n}y"
        self.words[w] = where
        return w

    def notes(self, m: Path, tops: tuple = ALL) -> list[str]:
        return sorted(p.relative_to(m).as_posix() for t in tops for p in (m / t).rglob("*.md"))

    def step(self) -> None:
        m, what = self.r.choice(self.machines), self.r.choices(list(WEIGHTS), list(WEIGHTS.values()))[0]
        before, refused = set(self.words), True
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                said, refused = getattr(self, what)(m), False
        except REFUSED as e:
            said = repr(e)[:100]
        except SystemExit as e:
            said = f"exit {str(e)[:80]}"
        self.log.append(f"{m.name} {what} {said}")
        if refused:  # what was not written cannot get lost
            text = b"".join(files(m).values()).decode("utf-8", "replace")
            for w in self.words.keys() - before:
                if w not in text:
                    del self.words[w]

    # sync
    def turn(self, m: Path, how: str = "") -> str:
        run, net, replace, merge, left = git.run, git.net, tree.replace, tree.merge, [self.r.randrange(45)]

        def cut(*args, **kw):
            left[0] -= 1
            if left[0] < 0:
                raise Killed
            return run(*args, **kw)

        def silent(brain, *args, **kw):
            before = sync.heads(brain)[2]
            out = net(brain, *args, **kw)
            if args[-1].endswith(":refs/heads/main"):
                git.run(brain, "update-ref", sync.remoteRef(), before)  # git notes the push only when the answer comes
                raise git.GitError("git push timed out")
            return out

        def held(brain, new, target, want, *same):
            if (m.name, target.as_posix().split(f"/{m.name}/", 1)[1]) in self.held_:
                raise PermissionError(13, "open")
            return replace(brain, new, target, want)

        def busy(*args):
            for _ in range(2):
                with contextlib.suppress(*REFUSED):
                    getattr(self, self.r.choice(MEANWHILE))(m)
            return merge(*args)
        with mock.patch.object(tree, "replace", side_effect=held), \
                mock.patch.object(git, "run", side_effect=cut if how == "kill" else run), \
                mock.patch.object(git, "net", side_effect=silent if how == "noAnswer" else net), \
                mock.patch.object(tree, "merge", side_effect=busy if how == "late" else merge):
            try:
                return sync.tick(m)
            except Killed:
                return "killed"

    def late(self, m): return self.turn(m, "late")

    def kill(self, m): return self.turn(m, "kill")

    def noAnswer(self, m): return self.turn(m, "noAnswer")

    def held(self, m):
        """A program holds some files open from now on, others not any more."""
        self.held_ = {x for x in self.held_ if self.r.random() < 0.6} | {(m.name, rel) for rel in self.r.sample(self.notes(m), 3)}
        return sorted(self.held_)

    # an agent
    def session(self, m):
        sid, done = f"{self.r.getrandbits(32):08x}", []
        data, shell = {"session_id": f"{sid}-0", "cwd": str(m)}, self.r.random() < 0.6
        journal.started(m, "claude", data)
        journal.prompted(m, "claude", data)
        if shell:
            journal.preToolUse({**data, "tool_name": "Bash", "tool_input": {"command": "x"}}, m)
        for _ in range(self.r.randrange(1, 5)):
            rel, what = self.r.choice(self.notes(m)), self.r.random()
            path, fixed = m / rel, rel.startswith(("memory", "plans", "diary"))
            if not shell or what < 0.5:
                journal.preToolUse({**data, "tool_name": "Edit", "tool_input": {"file_path": str(path)}}, m)
                self.addLine(path, rel)
                done.append(f"edit {rel}")
            elif what < 0.7 and not fixed:
                to = m / self.r.choice(["archive", "notes", "projects/shop"]) / path.name
                if not to.exists():
                    to.parent.mkdir(parents=True, exist_ok=True)
                    path.rename(to)
                    done.append(f"move {rel} -> {to.relative_to(m).as_posix()}")
            elif what < 0.85:
                new = f"notes/s{self.n}.md"
                write(m, new, f"# s\n{self.word(new)}\n{self.r.choice(TOPICS)}\n")
                done.append(f"write {new}")
            elif not fixed:
                trash.move(m, [str(path)])
                done.append(f"trash {rel}")
            if self.r.random() < 0.15:
                done.append(f"sync {self.turn(m)}")
        journal.stopped(m, "claude", data)
        if self.r.random() < 0.6:
            hooks.turnEnd(m)
        return sid, done

    def addLine(self, path: Path, rel: str) -> None:
        text = path.read_bytes().decode("utf-8")
        lines, block = text.split("\n"), text.find("<!-- brain:")
        top = text[:block].count("\n") if block >= 0 else len(lines)
        at = top if text.startswith("---") else self.r.randrange(min(1, top), max(1, top) + 1)
        mark = self.r.choice(["", "- ", "- [ ] " if rel.startswith("plans") else "* "])
        lines.insert(at, f"{mark}agent {self.word(rel)}{self.r.choice(['', '', ' [[app]]'])}")
        path.write_bytes("\n".join(lines).encode("utf-8"))

    def undo(self, m, force=False):
        found = [s for s in journal.sessions(m) if s["files"] and s["agent"] in ("claude", "undo", "web")]
        if not found:
            return None
        s = found[0] if self.r.random() < 0.6 else self.r.choice(found)
        items = [i for i in journal.plan(m, s) if i["action"] != "skip"]
        return s["id"], [x[:140] for x in journal.apply(m, s, items, force)]

    def undoForce(self, m): return self.undo(m, True)

    # the web page
    def webSave(self, m):
        store, rel = Store(m), self.r.choice(self.notes(m))
        note, w = notesPanel.note(store, rel), self.word(rel)
        try:
            notesPanel.save(store, {"path": rel, "hash": note["hash"], "text": note["text"].rstrip("\n") + f"\nweb {w}\n"})
        except BaseException:
            del self.words[w]
            raise
        return rel

    def item(self, m) -> tuple[Store, dict, dict]:
        store = Store(m)
        days = [d for d in plansPanel.data(store, {})["days"] if d["items"]]
        if not days:
            raise PanelError(404, "none")
        d = self.r.choice(days)
        i = self.r.choice(d["items"])
        return store, {"day": d["day"], "line": i["line"], "text": i["text"], "wasNotes": i["notes"]}, i

    def planAdd(self, m):
        plansPanel.add(Store(m), {"id": str(uuid.UUID(int=self.r.getrandbits(128))), "text": f"item {self.word('a plan')}", "day": day(self.r.choice((0, 0, 1)))})

    def planTick(self, m):
        store, body, i = self.item(m)
        plansPanel.setDone(store, {**body, "done": not i["done"]})
        return body["day"], body["text"], not i["done"]

    def planNote(self, m):
        store, body, i = self.item(m)
        plansPanel.editItem(store, {**body, "notes": f"{i['notes']}\nnote {self.word('a plan item')}".strip()})
        return body["text"]

    def planEdit(self, m):
        store, body, _ = self.item(m)
        plansPanel.editItem(store, {**body, "newDay": day(self.r.choice((0, 1)))})
        return body["day"], body["text"]

    def planMove(self, m): return plansPanel.moveOpen(Store(m), {"day": day(0), "newDay": day(1)})["moved"]

    def planDelete(self, m):
        store, body, _ = self.item(m)
        return plansPanel.deleteItem(store, body)["trashed"]

    def taskAdd(self, m):
        return tasks.add(m, f"task {self.word('a task')}", project=self.r.choice(["", "app", "shop"]), notes=f"note {self.word('a task')}")

    def task(self, m) -> dict:
        if not tasks.all(m):
            self.taskAdd(m)
        return self.r.choice(tasks.all(m))

    def taskProject(self, m):
        t = self.task(m)
        return tasks.edit(m, t["path"], t["hash"], project=self.r.choice(["", "app", "shop", "house"]))["path"]

    def taskStatus(self, m): return tasks.move(m, self.task(m)["path"], self.r.choice(["active", "waiting", "done"]))["path"]

    def taskNotes(self, m):
        t = self.task(m)
        return tasks.edit(m, t["path"], t["hash"], notes=f"{t['description']}\nmore {self.word('a task')}")["path"]

    def taskTrash(self, m):
        t = self.task(m)
        tasksPanel.trashTask(Store(m), {"path": t["path"], "hash": t["hash"]})
        return t["path"]

    # the rest
    def trash(self, m):
        rel = self.r.choice(self.notes(m, ("knowledge", "notes", "projects", "archive")) or [""])
        notesPanel.trashNote(Store(m), {"path": rel})
        return rel

    def restore(self, m):
        there = trash.entries(m)
        return trashPanel.restore(Store(m), {"id": self.r.choice(there)["id"]})["restored"] if there else None

    def empty(self, m):
        there = trash.entries(m)
        for w in re.findall(r"T\d+x\d+y", "\n".join((m / "trash" / e["id"]).read_text("utf-8", "replace") for e in there)):
            self.words.pop(w, None)
        trash.empty(m, yes=True)
        return len(there)

    def links(self, m): return auto.afterSession(m, hold=lambda: sync.held(m, 30))

    def card(self, m):
        when = datetime.now() - timedelta(days=self.r.choice((0, 1, 2, 3)))
        path = cards.cardPath(m, "claude", f"{self.r.getrandbits(32):08x}", when)
        write(m, path.relative_to(m).as_posix(), f"## {when:%Y-%m-%d %H:%M} \u00b7 topic {self.n} \u00b7 {path.stem[-8:]}\n- did {self.word('a card')}\n"
              f"**Decision:** use {self.word('a card')}\n**Open:** then {self.word('a card')}\n**Project:** {self.r.choice(['app', 'shop'])}\n")
        return path.name

    def archive(self, m): return cards.archive(m)

    def folder(self, m):
        src, dst = m / self.r.choice(["knowledge", "notes", "projects/house"]), m / f"areas/moved{self.n}"
        if src.is_dir() and not dst.exists():
            dst.parent.mkdir(exist_ok=True)
            src.rename(dst)
        return src.name, dst.name

    # the end
    def problems(self) -> list[str]:
        self.held_ = set()
        said = [[self.turn(m) for m in self.machines] for _ in range(4)][-1]
        bad = [f"the last sync turn says: {x}" for x in said if x not in ("ok", "pushed")]
        a, b = map(files, self.machines)
        if a != b:
            bad.append(f"the machines differ: {sorted(k for k in {*a, *b} if a.get(k) != b.get(k))[:5]}")
        text = b"\n".join([*a.values(), *b.values()]).decode("utf-8", "replace")
        bad += [f"lost: {w} of {where}" for w, where in self.words.items() if not re.search(rf"{w}\b", text)]
        bad += [f"merge marks in {k}" for k, v in a.items() if b"<<<<<<< " in v or b">>>>>>> " in v]
        bad += [f"files wait on {m.name}" for m in self.machines if (sync.home(m) / "applying.json").exists()]
        cameBack = any(x.split()[1] in ("undo", "undoForce", "restore") for x in self.log)  # may bring an item back beside itself
        for k, v in a.items():
            if k.startswith("plans/") and not cameBack:
                items = [i.text for i in planItems.items(v.decode("utf-8"))]
                bad += [f"twice in {k}: {x}" for x in {x for x in items if items.count(x) > 1}]
            elif k.endswith(".md") and not k.startswith(("trash/", ".")):
                block = re.search(r"<!-- brain:related start[^\n]*\n(.*?)<!-- brain:related end", v.decode("utf-8"), re.S)
                odd = [x for x in block[1].split("\n") if x.strip() and not re.match(r"^(## Related|- \[\[.*\]\])$", x)] if block else []
                bad += [f"in brain's block of {k}: {odd[:3]}"] if odd else []
        return bad


def run(seed: int) -> str | None:
    with Folder() as folder:
        days = Days(folder, seed)
        for _ in range(STEPS):
            days.step()
        bad = days.problems()
        return "\n".join([*bad[:12], "what happened:", *days.log]) if bad else None
