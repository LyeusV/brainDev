"""What changed in the folder while an agent worked: git writes down the state before and after a turn as two trees, in an index and an
object store of its own that go when the turn is over; the project's own git is only read. A folder without git is taken when it is small.
What git ignores, and the private folder and the trash of a brain, are left out. A change of the user or of another program in the meantime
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
# line ends as the project has them; no helper of the user's git runs
QUIET = ("-c", "core.autocrlf=input", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-c", "advice.addEmbeddedRepo=false", "-c", "core.fsync=none")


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
        self.cwd, self.place, self.before, self.env = Path(cwd), place, "", {}

    def git(self, *args: str, **kw) -> bytes:
        return git.run(self.cwd, *QUIET, *args, timeout=SECONDS, extra=self.env, **kw).stdout

    def tree(self) -> str:
        rest = [f":(exclude){name}" for name in LEFT] if paths.isBrain(self.cwd) else []
        self.git("add", "-A", "--ignore-errors", "--", ".", *rest, check=False)  # a file nobody may read is left out
        return self.git("write-tree").decode().strip()

    def begin(self) -> None:
        """The state before. When it cannot be had, there is nothing to say afterwards."""
        try:
            self.drop()
            self.place.mkdir(parents=True)
            found = git.run(self.cwd, "rev-parse", "--path-format=absolute", "--git-path", "index", "--git-path", "objects", timeout=SECONDS, check=False)
            index = str(self.place / "index")
            if not found.returncode:
                real, objects = found.stdout.decode("utf-8", "surrogateescape").splitlines()
                (self.place / "objects").mkdir()
                self.env = {"GIT_INDEX_FILE": index, "GIT_OBJECT_DIRECTORY": str(self.place / "objects"), "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
                if os.path.isfile(real):
                    shutil.copyfile(real, index)  # what did not change is not read again
            elif small(self.cwd):
                self.git("init", "-q", "--bare", str(self.place / "repo"))
                self.env = {"GIT_DIR": str(self.place / "repo"), "GIT_WORK_TREE": str(self.cwd), "GIT_INDEX_FILE": index}
            else:
                return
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
            return parsed(self.git(*args, "--numstat", "-z").decode("utf-8", "replace"), self.git(*args).decode("utf-8", "replace"))
        except Exception as e:  # noqa: BLE001  the turn has its end in any case
            hookSafe.record("agent.changes", e)
            return []
        finally:
            self.drop()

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
    out, size = [], PART
    for x in found[:FILES]:
        if size + len(x["diff"]) > PART:
            out.append([])
            size = 0
        out[-1].append(x)
        size += len(x["diff"]) + 200
    return out
