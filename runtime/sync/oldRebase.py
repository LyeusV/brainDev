"""What a brain of 0.24 or older may have left in .git/ (until then sync used `git rebase` in the brain's folder):
a rebase it was killed in, notes written while that was open, lines in .git/info/exclude for files over the limit.
Used once after the update; can go when nobody updates from 0.24 any more."""

import re
import shutil
from datetime import date
from pathlib import Path

from core import fsUtil
from sync import git, merge
from sync.git import GitError

MARK = "rebasing"    # .git/brain/: the open rebase is ours, not the user's
LATE = "lateEdits"   # .git/brain/: notes written while it was open


def recover(brain: Path) -> None:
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
