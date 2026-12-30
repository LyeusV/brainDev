"""What changed in the folder while an agent worked: git writes down the state before and after a turn as two trees, in an index and an
repository of its own that go when the turn is over; the project's own git is only read, and its config not even that: an agent could have
written a command there that git would run. A folder without git is taken when it is small.
What git ignores, repositories inside, large files, and the private folder and the trash of a brain are left out. A change of the user or of another program in the meantime
is seen as well: the page says "while it worked"."""

import os
import re
import shutil
import time
from pathlib import Path

from core import fsUtil, hookSafe, paths
from sync import git

SECONDS = 10  # one look at the folder; longer: this turn says nothing of its files
SMALL = (3000, 50 << 20)  # files and bytes of a folder without git
FILES, DIFF, ALL = 200, 12_000, 150_000  # shown: files, characters of one and of all
PART = 60_000  # characters of one entry
LEFT = ("private", "trash")
BIG = 20 << 20  # a file larger than this is not looked at
# line ends as the project has them; no helper of the user's git runs
QUIET = ("-c", "core.autocrlf=input", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-c", "advice.addEmbeddedRepo=false", "-c", "core.fsync=none", "-c", "core.compression=0")


def small(cwd: Path) -> bool:
    count, size, end = 0, 0, time.monotonic() + 2
    for folder, folders, names in os.walk(cwd):
        folders[:] = [f for f in folders if f != ".git"]
        for name in names:
            count += 1
            try:
                size += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                continue
        if count > SMALL[0] or size > SMALL[1] or time.monotonic() > end:
            return False
    return True


class Changes:
    """place: a folder of its own for this turn, outside the project."""

    def __init__(self, cwd: str, place: Path):
        self.cwd, self.top, self.place, self.before, self.env = Path(cwd), Path(cwd), place, "", {}

    def git(self, *args: str, **kw) -> bytes:
        return git.run(self.cwd, *QUIET, *args, timeout=SECONDS, extra=self.env, **kw).stdout

    def tree(self) -> str:
        rest = [f":(exclude){name}" for name in LEFT] if paths.isBrain(self.cwd) else []
        for name in self.git("ls-files", "-z", "-o", "-m", "--exclude-standard").decode("utf-8", "surrogateescape").split("\0"):
            if name and self.size(name) > BIG:
                rest.append(f":(exclude,literal){name}")
        self.git("add", "-A", "--ignore-errors", "--pathspec-from-file=-", "--pathspec-file-nul", data="\0".join([".", *rest]).encode("utf-8", "surrogateescape"), check=False)  # a file nobody may read is left out
        self.noLinks()
        return self.git("write-tree").decode().strip()

    def size(self, name: str) -> int:
        try:
            return os.lstat(self.cwd / name).st_size
        except OSError:
            return 0

    def noLinks(self) -> None:
        """Repositories inside this one are left out. In the index, git would ask them for their state, with their own config: a command in there would run."""
        found = [x.split("\t", 1)[1] for x in self.git("ls-files", "-z", "-s", "--full-name", ":/").decode("utf-8", "surrogateescape").split("\0") if x.startswith("160000 ")]
        if found:
            self.git("update-index", "-z", "--index-info", data="".join(f"0 {'0' * 40}\t{x}\0" for x in found).encode("utf-8", "surrogateescape"))

    def begin(self) -> None:
        """The state before. When it cannot be had, there is nothing to say afterwards."""
        try:
            self.drop()
            self.place.mkdir(parents=True)
            found = git.run(self.cwd, "rev-parse", "--path-format=absolute", "--show-object-format", "--show-toplevel", "--git-path", "objects", "--git-path", "info/exclude",
                            "--git-path", "index", timeout=SECONDS, check=False)
            if found.returncode and not small(self.cwd):
                return
            kind, top, objects, exclude, index = found.stdout.decode("utf-8", "surrogateescape").splitlines() if not found.returncode else ("sha1", str(self.cwd), "", "", "")
            self.top, own = Path(top), self.place / "repo"
            git.run(self.place, "init", "-q", "--bare", f"--object-format={kind}", str(own), timeout=SECONDS)
            self.env = {"GIT_DIR": str(own), "GIT_WORK_TREE": top, "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
            if os.path.isfile(exclude):
                (own / "info").mkdir(exist_ok=True)
                shutil.copyfile(exclude, own / "info/exclude")
            for f in (Path(index), *Path(index).parent.glob("sharedindex.*")) if os.path.isfile(index) else ():
                shutil.copyfile(f, own / f.name)  # what did not change is not read again
            if os.path.isfile(index):
                self.noLinks()
            self.before = self.tree()
        except (git.GitError, OSError, ValueError):
            self.before = ""

    def end(self) -> list[dict]:
        """[{path, was?, how: new|gone|"", plus, minus, diff, cut?}]; plus None: no text."""
        try:
            after = self.tree() if self.before else ""
            if after == self.before:
                return []
            args = ("diff", "--no-color", "--no-ext-diff", "--no-textconv", "-M", self.before, after)
            turned = self.git(*args, "--diff-filter=T", "--name-only", "-z").decode("utf-8", "replace")  # a file that is a link now: two pieces in one line of numbers
            args = (*args, "--diff-filter=t")
            found = parsed(self.git(*args, "--numstat", "-z").decode("utf-8", "replace"), self.git(*args).decode("utf-8", "replace"))
            found += [{"path": x, "how": "", "plus": None, "minus": None, "diff": ""} for x in turned.split("\0") if x]
            return [x for x in found if not any(self.hidden(x[k]) for k in ("path", "was") if k in x)]
        except Exception as e:  # noqa: BLE001  the turn has its end in any case
            hookSafe.record("agent.changes", e)
            return []
        finally:
            self.drop()

    def hidden(self, path: str) -> bool:
        """In the trash of a brain, or in a private folder anywhere in one."""
        all_ = path.split("/")
        return any(x.lower() in LEFT and any(paths.isBrain(self.top.joinpath(*all_[:k])) for k in (range(n + 1) if x.lower() == "private" else (n,))) for n, x in enumerate(all_[:-1]))

    def drop(self) -> None:
        if self.place.is_dir():
            shutil.rmtree(fsUtil.longPath(self.place), **fsUtil.RMTREE_READONLY)


def parsed(stat: str, patch: str) -> list[dict]:
    out, words, room = [], iter(stat.split("\0")), ALL
    blocks = re.split(r"(?m)^diff --git .*\n", patch)[1:]  # in the order of the numbers; a line of a file begins with a sign or a space
    for word in words:
        if not word:
            continue
        plus, minus, path = word.split("\t", 2)
        was = "" if path else next(words)
        path = path or next(words)
        block = blocks[len(out)] if len(out) < len(blocks) else ""
        head, sign, diff = block.partition("\n@@")
        diff = "@@" + diff if sign else ""
        x = {"path": path, "how": "new" if re.search("(?m)^new file", head) else "gone" if re.search("(?m)^deleted file", head) else "",
             "plus": int(plus) if plus != "-" else None, "minus": int(minus) if minus != "-" else None}
        limit = min(DIFF, max(room, 0))
        if len(diff) > limit:
            x["cut"], diff = True, diff[:diff.rfind("\n", 0, limit) + 1]
        room -= len(diff)
        out.append({**x, "diff": diff.rstrip("\n"), **({"was": was} if was else {})})
    return out


def parts(found: list[dict]) -> list[list[dict]]:
    """In entries that are not too long."""
    out, size = [], 0
    for x in found[:FILES]:
        if not out or size + len(x["diff"]) > PART:
            out.append([])
            size = 0
        out[-1].append(x)
        size += len(x["diff"]) + 200
    return out
