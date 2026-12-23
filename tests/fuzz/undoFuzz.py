"""brain undo (undo/journal.py): random turns of agents, with everything that can happen to a file (edit, delete, move, swap, a
folder in its place, names in other case, CRLF, BOM, binary, empty).

Even seeds: one session, undone: every file is as before, byte for byte; undo of the undo: as after it.
Odd seeds: two agents and the user on one brain, the first agent's session undone without --force: what the user wrote last
stays. In both nothing is lost: what was there is in its place or in trash/."""

import os
import random
import shutil
from pathlib import Path

from tests.fuzz.common import Folder, files

from trash import trash
from undo import journal

NAMES = ["notes/a.md", "notes/b.md", "notes/Işık ü.md", "projects/shop/shop.md", "projects/shop/plan b.md", "knowledge/k.md",
         "plans/plan-2026-12-23.md", "memory/rules.md", "resources/x/y/z.md", "inbox/pic.png", "archive/old.md", "notes/sub/a.md", "AGENTS.md"]
LINES = ["# x", "- [ ] süt", "word ışık", "", "```", "- a", "7", "42"]
DAMAGED = "The directory is not empty", "Directory not empty"  # the user's file lies in a folder where an old file belongs: said, not done


def content(r: random.Random) -> bytes:
    data = "\n".join(r.choice(LINES) for _ in range(r.randrange(7))).encode()
    return r.choice([data, data + b"\n", data.replace(b"\n", b"\r\n"), b"\xef\xbb\xbf" + data, b"", b"\0\1" + data, "şifre".encode("cp1254") + data])


def snap(brain: Path) -> dict[str, bytes]:
    return files(brain, ("trash", ".brain"))


def newBrain(folder: Path, r: random.Random) -> Path:
    brain = folder / "brain"
    (brain / ".brain").mkdir(parents=True)
    (brain / ".brain" / "version.txt").write_text("version: 0.0.0\n", encoding="utf-8")
    for rel in r.sample(NAMES, 9):
        (brain / rel).parent.mkdir(parents=True, exist_ok=True)
        (brain / rel).write_bytes(content(r) + f"base {rel}".encode())
    return brain


def act(r: random.Random, brain: Path) -> str:
    """One random change; what it was ("" none)."""
    there = sorted(snap(brain))
    what = r.choice(["edit"] * 5 + ["write", "write", "delete", "delete", "move", "move", "move", "case", "trash", "folder", "swap", "tree"])
    path = brain / (r.choice(there) if there else NAMES[0])
    rel = path.relative_to(brain).as_posix()
    if what == "tree":
        folder = brain / r.choice(["notes", "projects/shop", "resources/x"])
        shutil.rmtree(folder, ignore_errors=True)
        return f"rm -r {folder.name}"
    if what in ("write", "move", "case"):
        to = brain / (rel.upper().replace(".MD", ".md") if what == "case" else r.choice([*NAMES, f"notes/n{r.randrange(6)}.md"]))
        try:
            to.parent.mkdir(parents=True, exist_ok=True)
        except (FileExistsError, NotADirectoryError):
            return ""
        if to.is_dir() or what == "move" and to.exists() and r.random() < .5:
            return ""
        if what == "write":
            to.write_bytes(content(r))
        elif there:
            try:
                os.replace(path, to)
            except OSError:
                return ""
        return f"{what} {rel} -> {to.relative_to(brain).as_posix()}"
    if not there:
        return ""
    if what == "edit":
        path.write_bytes(content(r))
    elif what == "delete":
        path.unlink()
    elif what == "trash":
        try:
            trash.moveOne(brain, path)
        except trash.TrashError:
            return ""
    elif what == "folder":
        path.unlink()
        path.mkdir()
        (path / "in.md").write_bytes(content(r))
    else:
        other = brain / r.choice(there)
        one, two = path.read_bytes(), other.read_bytes()
        path.write_bytes(two)
        other.write_bytes(one)
        rel += f" <-> {other.relative_to(brain).as_posix()}"
    return f"{what} {rel}"


class Agent:
    def __init__(self, brain: Path, name: str, sid: str):
        self.brain, self.name, self.sid, self.new = brain, name, sid, True
        self.data = {"session_id": sid, "conversationId": sid, "cwd": str(brain)}
        if name != "codex":  # Codex runs its start hook with the first message
            journal.started(brain, name, self.data)

    def turn(self, work) -> None:
        if self.name == "codex" and self.new:
            journal.started(self.brain, self.name, self.data)
        self.new = False
        journal.prompted(self.brain, self.name, self.data)
        if self.name == "claude":  # a shell command may change anything
            journal.preToolUse({**self.data, "tool_name": "Bash", "tool_input": {"command": "x"}}, self.brain)
        work()
        journal.stopped(self.brain, self.name, self.data)


def differ(want: dict, got: dict) -> list[str]:
    return sorted(k for k in {*want, *got} if want.get(k) != got.get(k))


def undone(brain: Path, sid: str, force: bool) -> list[str]:
    session = journal.find(brain, sid)
    return journal.apply(brain, session, journal.plan(brain, session), force) if session else []


def run(seed: int) -> str | None:
    r = random.Random(seed)
    with Folder() as folder:
        brain, log, bad, last = newBrain(folder, r), [], [], {}
        agents = [Agent(brain, name, f"{x}{seed:07d}") for x, name in
                  zip("pq", r.sample(["codex", "claude", "antigravity"], 1 + seed % 2))]
        before = snap(brain)

        def work(who: str, most: int):
            def do() -> None:
                was = snap(brain)
                log.extend(f"{who}: {done}" for _ in range(r.randint(1, most)) if (done := act(r, brain)))
                last.update(dict.fromkeys(differ(was, snap(brain)), who))
            return do
        if len(agents) == 1:
            for _ in range(r.randint(1, 3)):
                agents[0].turn(work("agent", 5))
        else:
            for _ in range(r.randint(2, 5)):
                n = r.randrange(3)
                work("user", 3)() if n == 2 else agents[n].turn(work(agents[n].name, 3))
            if r.random() < .5:
                work("user", 1)()
        after = snap(brain)
        said = undone(brain, agents[0].sid, force=len(agents) == 1)
        now = snap(brain)
        if len(agents) == 1:
            if wrong := differ(before, now):
                bad.append(f"not as before the session: {wrong}")
        elif "antigravity" not in [a.name for a in agents]:  # its turns have no beginning: the user's changes between them count as its own
            if wrong := [k for k in differ(after, now) if last.get(k) == "user"]:
                bad.append(f"over what the user wrote: {wrong}")
        kept = {*now.values(), *files(brain / "trash", ()).values()} if (brain / "trash").is_dir() else {*now.values()}
        if lost := [k for k, v in after.items() if v.strip() and v not in kept]:
            bad.append(f"lost: {lost}")
        if failed := [x for x in said if x.startswith("failed") and not any(d in x for d in DAMAGED)]:
            bad.append(f"failed: {failed}")
        if said and said[-1].startswith("to take this undo back"):
            undone(brain, said[-1].split()[-2], force=True)
            if wrong := differ(after, snap(brain)):
                bad.append(f"undo of the undo is not as after the session: {wrong}")
        return "\n".join([*bad, "what happened:", *log, "undo said:", *said]) if bad else None
