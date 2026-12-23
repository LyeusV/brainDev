"""What a brain of 0.24 or older may have left in .git/ (until then sync used `git rebase` in the brain's folder):
a rebase it was killed in, notes written while that was open, lines in .git/info/exclude for files over the limit.
Used once after the update; can go when nobody updates from 0.24 any more."""

import re
import shutil
from datetime import date
from pathlib import Path

from core import fsUtil
from sync import git, merge, tree
from sync.git import GitError

MARK = "rebasing"    # .git/brain/: the open rebase is ours, not the user's
LATE = "lateEdits"   # .git/brain/: notes written while it was open


def recover(brain: Path, remoteRef: str = "") -> None:
    """remoteRef: given on the first turn of this version after an older one."""
    g = Path(brain) / ".git"
    mark, late = g / "brain" / MARK, g / "brain" / LATE
    if mark.exists():
        if any((g / d).is_dir() for d in ("rebase-merge", "rebase-apply")):
            saveLate(brain, g, late)
            git.run(brain, "rebase", "--abort", check=False)
            if any((g / d).is_dir() for d in ("rebase-merge", "rebase-apply")):
                raise GitError("a half-done merge could not be undone; look at `git status` in the brain")
    putLate(brain, late)
    mark.unlink(missing_ok=True)
    if remoteRef:
        halfSwitched(Path(brain), remoteRef)


def halfSwitched(brain: Path, remoteRef: str) -> None:
    """A rebase that could not begin because a program held a note (`could not detach HEAD`): the other machine's files are in
    place, our commit is still the newest one. The next look would take them for our edits and so undo what we wrote: our texts
    go back into their places first, and are merged."""
    head, remote = (git.text(brain, "rev-parse", "-q", "--verify", x, check=False) for x in ("HEAD", remoteRef))
    base = git.text(brain, "merge-base", head, remote, check=False) if head and remote else ""
    if not base or base in (head, remote) or tree.ownWork(brain):
        return
    was, ours, theirs = (tree.ls(brain, x) for x in (base, head, remote))

    def here(path: str) -> str | None:
        try:
            return tree.sha(brain, path, Path(fsUtil.longPath(brain / path)), [x[path][1] for x in (ours, theirs) if path in x])
        except OSError:
            return ""
    if not any(here(p) == e[1] for p, e in theirs.items() if e != was.get(p) and e != ours.get(p)):
        return
    for path, (mode, sha) in ours.items():
        if mode in (tree.FILE, tree.PROGRAM) and was.get(path) != ours[path] != theirs.get(path) \
                and here(path) == (theirs[path][1] if path in theirs else None):
            fsUtil.atomicWrite(brain / path, tree.blob(brain, sha), root=brain)


def saveLate(brain: Path, g: Path, late: Path) -> None:
    """Undoing the rebase throws away what was written since: keep the files that hold neither side's text nor git's own
    half-done one."""
    sides = [(g / d / name).read_text(encoding="utf-8").strip() for d in ("rebase-merge", "rebase-apply")
             for name in ("orig-head", "onto") if (g / d / name).is_file()]
    unmerged = set(git.names(git.run(brain, "diff", "--name-only", "--diff-filter=U", "-z").stdout))
    changed = set(git.names(git.run(brain, "diff", "--name-only", "--no-renames", "--diff-filter=AMU", "-z").stdout))
    for rel in changed | unmerged:
        path = Path(brain) / rel
        if not path.is_file():
            continue
        now = path.read_bytes()
        known = [git.run(brain, "show", f"{side}:{rel}", check=False) for side in sides]
        if any(k.returncode == 0 and k.stdout == now for k in known):
            continue
        if rel in unmerged:
            base, remote, ours = (git.run(brain, "show", f":{n}:{rel}", check=False) for n in (1, 2, 3))
            if remote.returncode == 0 and ours.returncode == 0 and \
                    merge.sameButMarkers(now, merge.byLine(base.stdout if base.returncode == 0 else b"", remote.stdout, ours.stdout)[0]):
                continue
        kept = late / rel
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(now)


def putLate(brain: Path, late: Path) -> None:
    """Put them back in place (also after a second power cut in between); one with git's marks in it goes next to the note."""
    if not late.is_dir():
        return
    for f in [f for f in late.rglob("*") if f.is_file()]:
        target, data = Path(brain) / f.relative_to(late), f.read_bytes()
        if any(x.startswith(merge.MARKERS[0]) for x in data.split(b"\n")):
            day, n = f"{target.stem}.conflict-unfinished-{date.today():%Y-%m-%d}", 1
            while (side := target.with_name(day + (f"-{n}" if n > 1 else "") + target.suffix)).exists():
                n += 1
            target = side
        fsUtil.atomicWrite(target, data)
    shutil.rmtree(late)


def cleanExclude(brain: Path, big: list) -> None:
    """Files over the limit were listed in .git/info/exclude; now they are only skipped."""
    exclude = Path(brain) / ".git" / "info" / "exclude"
    if big and exclude.is_file():
        ours = {"/" + re.sub(r"([\\*?\[\]!# ])", r"\\\1", str(rel)) for rel in big}
        kept = [x for x in exclude.read_text(encoding="utf-8").splitlines() if x not in ours]
        exclude.write_bytes(("\n".join(kept) + "\n").encode("utf-8"))
