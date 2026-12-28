"""brain rollback: put back the system files (or the whole brain) from a deploy backup.

--all, all or nothing: the backup is first copied into the brain (paths.ROLLING), then every folder is swapped by two renames
(the current one goes to trash/<stamp>/), .brain/ last and file by file, so there is always a runtime. Something fails: every
swap is undone. The computer goes off half way: plan.json is still there and the next brain command finishes it (resume);
sync waits until then (sync.enabled).
"""

import json
import os
import shutil
import sys
from contextlib import nullcontext, suppress
from datetime import datetime
from pathlib import Path

from clients import agents
from core import fsUtil, lock, paths
from install import manifest, pathSetup, swap, update, userBlock
from install.deploy import MANAGED_FILES, RUNTIME_DIR, STATE, manifestFiles, present, restartPrograms, tidy
from sync import sync
from trash import trash
from undo import journal

KEEP_IN_PLACE = {".git", trash.TRASH, paths.ROLLING}  # --all: never moved nor overwritten
LAST = {f"{RUNTIME_DIR}/{manifest.FILE}": 1, f"{RUNTIME_DIR}/{update.VERSION_FILE}": 2, f"{RUNTIME_DIR}/brain.py": 3}  # an old
# brain.py does not know that something is unfinished: the one that does (0.26.0 and newer) stays until the end
FROM = "from.txt"  # in ROLLING: the backup this rollback is for


def trashStamp(brain: Path) -> str:
    """trash/<YYYY-MM-DD-HHmm> folder name, like brain trash; a suffix if that minute is taken."""
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    name, n = stamp, 2
    while (brain / trash.TRASH / name).exists():
        name, n = f"{stamp}-{n}", n + 1
    return name


def rollback(brain: Path, name: str | None, listOnly: bool, whole: bool = False) -> None:
    """Put the system files of a backup back. Notes and memory stay as they are now.
    whole: put the whole brain back (notes too). The current items move to trash/<stamp>/ first (K17: nothing
    is deleted) and are also backed up; .git and trash/ stay as they are."""
    found = update.backups(brain)
    if listOnly or not found:
        print("\n".join(f"{b.name}  version {update.installed(b).get('version', '?')}" for b in found)
              or f"no backups in {update.backupDir(brain)}")
        return
    if not name:  # cut short before it swapped: its own backup of the state before is the newest now, but not the one meant
        with suppress(OSError):
            name = next((b.name for b in found if b.name == fsUtil.readText(brain / paths.ROLLING / FROM)), None)
    src = next((b for b in found if b.name == name), None) if name else found[0]
    if src is None:
        sys.exit(f"error: no backup {name}; see brain rollback --list")
    locked(brain, lambda: putBack(brain, src, whole))


def locked(brain: Path, work) -> None:
    try:
        with lock.held(brain, "deploy", wait=10), sync.held(brain, 60) if sync.enabled(brain) else nullcontext():
            with journal.others(brain, "update"):  # no session's work (brain undo)
                work()
    except lock.Busy:
        sys.exit(f"error: an update or a sync of {brain} is running; try again in a minute.")
    except swap.Blocked as e:
        sys.exit(f"error: {e}")
    update.finished(brain)
    restartPrograms(brain)


def putBack(brain: Path, src: Path, whole: bool) -> None:
    if whole:
        wholeBrain(brain, src)
        return
    try:
        system(brain, src)
    except swap.Blocked as e:
        raise swap.Blocked(f"nothing was rolled back: {e}. Close the program that uses it, then run it again.") from None
    print(f"rolled back system files to {src.name} (version {update.installed(brain).get('version', '?')}); "
          f"notes untouched. Full copy of that time: {src}")


# ---- the whole brain ----

def tops(folder: Path, brain: Path) -> list[str]:
    """Files and folders at the top of the brain (or a backup of it) that --all swaps. Links are not in a backup: they stay."""
    return sorted(p.name for p in folder.iterdir() if p.name not in KEEP_IN_PLACE and not fsUtil.isLink(brain / p.name))


def drop(folder: Path) -> None:
    shutil.rmtree(fsUtil.longPath(folder), ignore_errors=True)


def dropCopy(brain: Path) -> None:
    """What a rollback left that was cut short before it swapped anything. Not while one is running."""
    with suppress(lock.Busy), lock.held(brain, "deploy", wait=0):
        if not paths.rollingBack(brain):
            drop(brain / paths.ROLLING)


def wholeBrain(brain: Path, src: Path) -> None:
    try:  # before anything else: the usual case is a program that is still open
        for name in tops(brain, brain):
            if name != RUNTIME_DIR and (why := swap.whyNot(brain / name)):
                raise swap.Blocked(f"{swap.busyPart(brain / name).relative_to(brain).as_posix()} {why}")
        swap.check(brain, runtimeFiles(brain, src / RUNTIME_DIR))
    except swap.Blocked as e:
        raise swap.Blocked(f"nothing was rolled back: {e}. Close the program that uses it (editor, Obsidian, a terminal in that "
                           "folder), then run it again.") from None
    coming = brain / paths.ROLLING
    drop(coming)  # a copy that was cut short; nothing was swapped then
    try:
        fsUtil.atomicWrite(coming / FROM, src.name)
        before = update.backup(brain, protect=src)
        for name in tops(src, brain):
            if (src / name).is_dir():
                shutil.copytree(fsUtil.longPath(src / name), fsUtil.longPath(coming / "new" / name))
            else:
                fsUtil.copyFile(src / name, coming / "new" / name)
        fsUtil.atomicWrite(coming / "plan.json", json.dumps({"backup": src.name, "before": str(before), "trash": trashStamp(brain),
                                                             "old": tops(brain, brain), "new": tops(src, brain)}, indent=2))
    except (OSError, KeyboardInterrupt, SystemExit) as e:  # SystemExit: update.backup
        drop(coming)
        raise swap.Blocked(f"nothing was rolled back: the backup could not be copied ({str(e)[:300]})") from None
    finish(brain, undo=True)


def finish(brain: Path, undo: bool) -> None:
    """Swap what is not swapped yet; what is where says how far it got. undo: when something fails, put everything back."""
    plan, new = brain / paths.ROLLING / "plan.json", brain / paths.ROLLING / "new"
    data = json.loads(fsUtil.readText(plan))
    gone, moved = brain / trash.TRASH / data["trash"], []

    def move(a: Path, b: Path) -> None:
        b.parent.mkdir(parents=True, exist_ok=True)
        fsUtil.replace(a, b)
        moved.append((a, b))
    try:
        for name in sorted({*data["old"], *data["new"]} - {RUNTIME_DIR}):
            here = brain / name
            if not os.path.lexists(new / name) if name in data["new"] else os.path.lexists(gone / name):
                continue  # done before it was cut short
            if os.path.lexists(here):  # also what a program made again meanwhile
                move(here, trash.freePlace(brain, name, data["trash"]))
            if name in data["new"]:
                move(new / name, here)
        files = runtimeFiles(brain, new / RUNTIME_DIR)
        known = manifest.read(brain).get("files") or {}
        swap.check(brain, files)
        manifest.keep(brain, [rel for rel in files if rel not in STATE and (brain / rel).is_file() and swap.differs(brain / rel, files[rel])
                              and manifest.digest(rel, (brain / rel).read_bytes()) != known.get(rel)])
        swap.write(brain, files, LAST)
    except (OSError, fsUtil.WriteRefused, swap.Blocked, KeyboardInterrupt) as e:
        if not undo:
            raise swap.Blocked(f"a rollback was cut short and could not be finished now: {e}. Close the program that uses it, then "
                               "run brain rollback again.") from None
        try:
            for a, b in reversed(moved):
                fsUtil.replace(b, a)
        except OSError as again:
            raise swap.Blocked(f"the rollback stopped half way ({e}) and could not be undone ({again}). Nothing is lost: close the "
                               "program that uses it, then run brain rollback again; it finishes the job.") from None
        plan.unlink(missing_ok=True)
        drop(plan.parent)
        with suppress(OSError):
            gone.rmdir()
        raise swap.Blocked(f"nothing was rolled back: {e or 'stopped'}. Everything is as it was.") from None
    swap.whyNot(plan)  # waits for an antivirus that just looks at it
    try:
        plan.unlink()  # from here on it is done
        drop(plan.parent)
    except OSError:
        print(f"note: delete the folder {plan.parent} yourself, sync waits until it is gone")
    tidy(brain)
    print(f"rolled back the whole brain to {data['backup']} (version {update.installed(brain).get('version', '?')}). "
          f"State before the rollback: {trash.TRASH}/{data['trash']}/ and {data['before']}")


def runtimeFiles(brain: Path, root: Path) -> dict[str, bytes | None]:
    """What makes .brain/ the one in root (a backup's): path -> content, None: remove. What brain never shipped stays."""
    if not (root / "brain.py").is_file():
        return {}
    files: dict[str, bytes | None] = {rel: None for rel in owned(brain, []) if rel.startswith(f"{RUNTIME_DIR}/")}
    return files | {f"{RUNTIME_DIR}/{f.relative_to(root).as_posix()}": f.read_bytes() for f in fsUtil.walkFiles(root, {"__pycache__"})
                    if f.name != pathSetup.EXE}


def resume(brain: Path) -> None:
    """Finish a `rollback --all` that was cut short (the computer went off). Waits when it is running right now."""
    out, sys.stdout = sys.stdout, sys.stderr  # the command that runs next may print JSON
    try:
        locked(brain, lambda: finish(brain, undo=False) if paths.rollingBack(brain) else None)
    finally:
        sys.stdout = out


# ---- the system files ----

def owned(brain: Path, names: list[str]) -> set[str]:
    """Files in the places deploy owns that deploy wrote (manifest). A brain without a manifest: all of them."""
    known = manifestFiles(brain) | set(manifest.templates(brain))
    here = {*names, *present(brain), *manifest.templates(brain)}
    return {rel for rel in here if (brain / rel).is_file() and (rel in known or rel in STATE or not known)}


def system(brain: Path, src: Path) -> None:
    """The system files of the backup back. What deploy never wrote (own brain-* skills, files in .brain/), the user
    rules in AGENTS.md and the user's entries in the agents' hook files stay; a system file or template the user
    changed is copied to trash/ first (K17)."""
    names = [*MANAGED_FILES]
    now, old = owned(brain, names), owned(src, names)
    old |= {rel for rel in manifest.templates(brain) if (src / rel).is_file()}  # a backup from before templates were recorded
    files: dict[str, bytes | None] = {rel: None for rel in now} | {rel: (src / rel).read_bytes() for rel in old}
    known = {**(manifest.read(brain).get("files") or {}), **manifest.templates(brain)}
    keep = []
    for rel, new in sorted(files.items()):
        dst = brain / rel
        if rel in STATE or not dst.is_file():
            continue
        have = dst.read_bytes()
        if rel == userBlock.FILE and new is not None:
            files[rel] = new = userBlock.merge(new, have)
            if userBlock.user(have) and userBlock.user(have) != userBlock.user(new):  # the old file has no block for them
                keep.append(rel)
                continue
        if new != have and manifest.digest(rel, have) != known.get(rel):
            if rel.startswith("templates/"):  # the user's own template now
                del files[rel]
            else:
                keep.append(rel)
    files |= agents.asIn(brain, src)
    swap.check(brain, files)
    for copy in manifest.keep(brain, keep):
        print(f"note: your version of {copy.split('/', 2)[2]} is in {copy}")
    cut = update.unfinished(brain)
    update.begun(brain, src)
    try:
        swap.write(brain, files, LAST)
    except (swap.Blocked, KeyboardInterrupt) as e:
        if not getattr(e, "mixed", False) and not cut:
            update.finished(brain)  # everything is as it was: not a mix that an update left
        raise
    tidy(brain)
