"""Random days of two or three machines: edits, moves, deletes, turns, and turns that are disturbed (a file open in a program,
a process that ends midway, a note saved while the merge runs, a push whose answer never comes). At the end every machine holds the same notes and every line
somebody added and nobody removed. Longer runs: BRAIN_FUZZ=<first seed>:<last seed> python tools/test.py testFuzz"""

import os
import random
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests import helpers  # noqa: F401

from sync import git, sync, tree

STEPS = 16
SEEDS = range(*map(int, os.environ.get("BRAIN_FUZZ", "1:7").split(":")))
PLAN, DIARY = "plans/plan-2026-12-22.md", "diary/diary-2026-12-22.md"
START = {
    PLAN: "# 2026-12-22\n\n## Plan\n- [ ] milk\n- [ ] report\n  - [ ] intro\n  - [ ] end\n- [ ] walk\n\n## Notes\none line\n",
    DIARY: "# 2026-12-22\n\nUp early.\n\n- tea\n- went out\n",
    "memory/rules.md": "# Rules\n- one\n- two\n- three\n- four\n",
    "projects/app/app.md": "---\nstatus: active\n---\n# App\n\n" + "".join(f"part {i} ğüşıöç\n\n" for i in range(8)),
    "notes/crlf.md": "one\r\ntwo\r\nthree\r\nfour\r\nfive\r\n", "notes/noEnd.md": "first\nsecond\nlast line has no end",
    "notes/free.md": "".join(f"line {i}\n" for i in range(12)), "notes/çalışma notu.md": "ş\nğ\nı\n"}
WEIGHTS = {"add": 5, "item": 6, "tick": 4, "drop": 2, "change": 3, "new": 3, "same": 1, "trash": 2, "move": 1, "rename": 1, "again": 1,
           "turn": 7, "all": 2, "open": 3, "kill": 3, "late": 2, "noAnswer": 3}


class Killed(BaseException):
    pass


class Days:
    def __init__(self, root: Path, seed: int):
        self.rnd, self.seed, self.n, self.log = random.Random(seed), seed, 0, []
        self.lines: dict[str, str] = {}   # a word somebody wrote -> where
        self.quiet: set[str] = set()      # files nobody touched since all machines were equal
        self.open: set[tuple] = set()     # (machine, file) held by a program: cannot be replaced
        self.gone: set[str] = set()       # trashed while quiet, not written again: must not come back
        remote = root / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
        self.machines = [root / f"m{i}" for i in range(self.rnd.choice((2, 2, 3)))]
        for m in self.machines:
            if m == self.machines[0]:
                for rel, text in START.items():
                    self.write(m, rel, text)
                sync.init(m, str(remote))
            else:
                subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "-q", str(remote), str(m)], check=True)
                sync.turnOn(m)
            cfg = sync.config(m)
            cfg["machine"] = m.name
            sync.saveConfig(m, cfg)

    def write(self, m: Path, rel: str, text: str) -> None:
        (m / rel).parent.mkdir(parents=True, exist_ok=True)
        (m / rel).write_bytes(text.encode("utf-8"))

    def touch(self, rel: str) -> None:
        self.quiet.discard(rel)
        self.gone.discard(rel)

    def notes(self, m: Path) -> list[str]:
        return sorted(p.relative_to(m).as_posix() for top in ("plans", "diary", "memory", "projects", "notes")
                      for p in (m / top).rglob("*.md"))

    def word(self, rel: str) -> str:
        self.n += 1
        self.lines[f"T{self.seed}x{self.n}y"] = rel
        return f"T{self.seed}x{self.n}y"

    def step(self) -> None:
        m, what = self.rnd.choice(self.machines), self.rnd.choices(list(WEIGHTS), list(WEIGHTS.values()))[0]
        self.log.append((m.name, what))
        if what == "open":
            self.open = {x for x in self.open if self.rnd.random() < 0.7} | {(m.name, rel) for rel in self.rnd.sample(self.notes(m), 3)}
            return
        if what in ("turn", "all", "kill", "late", "noAnswer"):
            for x in self.machines if what == "all" else [m]:
                self.turn(x, what)
            return
        if what in ("new", "same"):  # same: the name another machine may choose too
            rel = f"notes/new {self.n}.md" if what == "new" else "notes/note-2026-12-22.md"
            if not (m / rel).exists():
                self.touch(rel)
                self.write(m, rel, f"text {self.word(rel)}\n")
            return
        found = self.notes(m)
        inUse = [rel for name, rel in sorted(self.open) if name == m.name and rel in found]
        if inUse and self.rnd.random() < 0.6:  # the program that holds it is the one that writes it
            found = inUse
        rel = PLAN if what in ("item", "tick") and PLAN in found else self.rnd.choice(found or [""])
        if not rel:
            return
        self.log[-1] += (rel,)
        self.edit(m, what, rel)

    def edit(self, m: Path, what: str, rel: str) -> None:
        file, rnd = m / rel, self.rnd
        if what in ("trash", "move", "rename"):
            to = {"trash": f"trash/2026-12-22-10{self.n:02}/{rel}", "move": f"archive/{file.name}",
                  "rename": f"notes/renamed {self.n}.md"}[what]
            if not (m / to).exists():
                (m / to).parent.mkdir(parents=True, exist_ok=True)
                file.rename(m / to)
                onlyHere = rel.startswith("notes/new ") and not any((x / rel).exists() for x in self.machines)
                if what == "trash" and (rel in self.quiet or onlyHere):
                    self.gone.add(rel)
                self.quiet.discard(rel)
            return
        raw = file.read_bytes().decode("utf-8")
        end = "\r\n" if "\r\n" in raw else "\n"
        lines = raw.replace("\r\n", "\n").split("\n")
        at = rnd.randrange(len(lines))
        old = re.findall(r"T\d+x\d+y", "\n".join(lines) if what == "again" else lines[at])
        if what == "add":
            lines.insert(at, rnd.choice(["", "- ", "  ", "> "]) + "added " + self.word(rel))
        elif what == "item":
            lines.insert(at, rnd.choice(["", "  ", "    "]) + "- [ ] " + self.word(rel))
        elif what == "tick":
            lines = [x.replace("- [ ]", "- [x]") if i == at else x for i, x in enumerate(lines)]
        elif what == "drop":
            del lines[at]
            [self.lines.pop(w, None) for w in old]
        elif what == "change":
            lines[at] += f" changed {self.word(rel)}"
        elif what == "again":
            [self.lines.pop(w, None) for w in old]
            lines = ["anew " + self.word(rel), "a", "b", "c"]
        self.touch(rel)
        file.write_bytes(end.join(lines).encode("utf-8"))

    def turn(self, m: Path, how: str = "") -> str:
        run, replace, merge, net = git.run, tree.replace, tree.merge, git.net
        left = [self.rnd.randrange(40)]

        def cut(*a, **k):
            left[0] -= 1
            if left[0] < 0:
                raise Killed
            return run(*a, **k)

        def held(brain, new, target, want, *same):
            if (m.name, target.as_posix().split(f"/{m.name}/", 1)[1]) in self.open:
                raise PermissionError(13, "open in a program")
            return replace(brain, new, target, want, *same)

        def late(*a):
            for rel in self.rnd.sample(self.notes(m), 1):
                self.edit(m, "change", rel)
            return merge(*a)

        def silent(brain, *a, **k):
            before = sync.heads(brain)[2]
            out = net(brain, *a, **k)
            if a[-1].endswith(":refs/heads/main"):
                git.run(brain, "update-ref", sync.remoteRef(), before)  # git notes the push only when the answer comes
                raise git.GitError("git push timed out")
            return out
        with mock.patch.object(tree, "replace", side_effect=held), \
                mock.patch.object(git, "run", side_effect=cut if how == "kill" else run), \
                mock.patch.object(git, "net", side_effect=silent if how == "noAnswer" else net), \
                mock.patch.object(tree, "merge", side_effect=late if how == "late" else merge):
            try:
                result = sync.tick(m)
            except Killed:
                result = "killed"
        if how == "all":
            self.quiet = set(self.notes(m)) if m == self.machines[-1] and not self.open else set()
        self.log.append((m.name, how or "turn", result))
        return result

    def files(self, m: Path) -> dict[str, bytes]:
        return {p.relative_to(m).as_posix(): p.read_bytes() for p in m.rglob("*") if p.is_file() and ".git" not in p.relative_to(m).parts}

    def problems(self) -> list[str]:
        self.open = set()
        last = [[self.turn(m) for m in self.machines] for _ in range(3)][-1]
        bad = [f"turn: {r}" for r in last if r not in ("ok", "pushed")]
        have = [self.files(m) for m in self.machines]
        bad += [f"{m.name} differs: {[k for k in {**have[0], **h} if have[0].get(k) != h.get(k)][:4]}" for m, h in zip(self.machines, have) if h != have[0]]
        text = b"\n".join(have[0].values()).decode("utf-8")
        bad += [f"LOST {w} of {rel}" for w, rel in self.lines.items() if w not in text]
        bad += [f"came back: {rel}" for rel in self.gone if rel in have[0]]
        bad += [f"marks in {k}" for k, v in have[0].items() if b"<<<<<<< " in v or b">>>>>>> " in v]
        bad += [f"{m.name} waits" for m in self.machines if (sync.home(m) / tree.WAITING).exists()]
        return bad


class TestFuzz(unittest.TestCase):
    """The seeds in six tests, so that they can run at once."""

    def days(self, nth):
        for seed in SEEDS[nth::6]:
            with self.subTest(seed=seed), tempfile.TemporaryDirectory() as tmp:
                days = Days(Path(tmp), seed)
                for _ in range(STEPS):
                    days.step()
                self.assertEqual(days.problems(), [], "\n".join(map(str, days.log)))

    def testRandomDaysA(self):
        self.days(0)

    def testRandomDaysB(self):
        self.days(1)

    def testRandomDaysC(self):
        self.days(2)

    def testRandomDaysD(self):
        self.days(3)

    def testRandomDaysE(self):
        self.days(4)

    def testRandomDaysF(self):
        self.days(5)


if __name__ == "__main__":
    unittest.main()
