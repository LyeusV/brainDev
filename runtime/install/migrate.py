"""brain migrate [--preview]: bring a brain's data to the newest format (docs/design.md, brain format section).

Steps are install/migrations/m<NNN><name>.py, run in number order. Each has FROM, TO, TITLE and plan(brain) -> list of
Change; plan() only reads, so --preview shows exactly what apply does. A step must be idempotent: after it ran,
plan() returns no file changes (only notes). Before applying, the whole brain is backed up (same backups as deploy).
manifest.json `format` is set to a step's TO only after all its changes worked; a run that stopped half way
is finished by running it again (already done changes are planned as nothing).
Nothing is deleted: files are written, moved (never over an existing file) or moved to trash/<stamp>/.
"""

import importlib
import json
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from core import fsUtil, lock, paths
from install import manifest, update

STEPS_DIR = Path(__file__).resolve().parent / "migrations"
NOTICE_LINES = 15  # deploy shows at most this many planned changes


@dataclass
class Change:
    """kind: write (data = new text), move (to dst), trash (to trash/<stamp>/<rel>), note (nothing done: the user decides)."""
    kind: str
    rel: str
    data: str = ""
    dst: str = ""
    why: str = ""

    def line(self, brain: Path) -> str:
        why = f" ({self.why})" if self.why else ""
        if self.kind == "write":
            return f"{'update' if (brain / self.rel).exists() else 'add'} {self.rel}{why}"
        if self.kind == "move":
            return f"move {self.rel} -> {self.dst}{why}"
        if self.kind == "trash":
            return f"trash {self.rel}{why}"
        return f"leave {self.rel}{why}"


def steps() -> list:
    """Step modules in number order."""
    names = sorted(f.stem for f in STEPS_DIR.glob("m[0-9][0-9][0-9]*.py"))
    return [importlib.import_module(f"install.migrations.{n}") for n in names]


def pending(brain: Path) -> list:
    fmt = manifest.brainFormat(brain)
    return [s for s in steps() if s.FROM >= fmt]


def setFormat(brain: Path, fmt: int) -> None:
    data = manifest.read(brain)
    data["format"] = fmt
    fsUtil.atomicWrite(manifest.path(brain), json.dumps(data, indent=2) + "\n", root=brain)


def trashDir(brain: Path) -> str:
    """trash/<YYYY-MM-DD-HHmm>[-n] that does not exist yet (relative to the brain)."""
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    name, n = stamp, 2
    while (brain / "trash" / name).exists():
        name, n = f"{stamp}-{n}", n + 1
    return f"trash/{name}"


def apply(brain: Path, c: Change, trash: str) -> None:
    src = brain / c.rel
    if c.kind == "write":
        fsUtil.atomicWrite(src, c.data, root=brain)
    elif c.kind in ("move", "trash"):
        dst = brain / (c.dst if c.kind == "move" else f"{trash}/{c.rel}")
        fsUtil.check(dst, brain)
        if dst.exists():
            raise FileExistsError(f"{dst.relative_to(brain).as_posix()} exists; not overwritten")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))


def planLines(brain: Path) -> list[str]:
    """What `brain migrate` would do now, one line per change ([] if nothing is pending)."""
    todo = pending(brain)
    if not todo:
        return []
    first, rest = todo[0], todo[1:]
    out = [f"step {first.__name__.rsplit('.', 1)[1]}: {first.TITLE}"]
    out += [f"  {c.line(brain)}" for c in first.plan(brain)]
    out += [f"step {s.__name__.rsplit('.', 1)[1]}: {s.TITLE} (planned after the step above)" for s in rest]
    return out


def notice(brain: Path) -> str:
    """For deploy: the pending migration, shortened; empty if none."""
    lines = planLines(brain)
    if not lines:
        return ""
    more = f"\n  +{len(lines) - NOTICE_LINES} more" if len(lines) > NOTICE_LINES else ""
    cmd = f"python {brain / '.brain' / 'brain.py'} migrate"
    return (f"migration pending: brain data format {manifest.brainFormat(brain)} -> {manifest.FORMAT}. "
            f"Nothing was moved yet; planned:\n" + "\n".join(lines[:NOTICE_LINES]) + more +
            f"\nRun `{cmd} --preview` to see all, then `{cmd}` (a full backup is made first).")


def runningVersion() -> str:
    """Version of the code running now: its brain's version.txt when deployed, else brainDev's VERSION."""
    if paths.DEPLOYED:
        return update.installed(paths.ROOT).get("version", "")
    f = paths.ROOT / "VERSION"
    return fsUtil.readText(f).strip() if f.is_file() else ""


def oldRuntime(brain: Path) -> str:
    """Why the brain's own .brain/ is older than this code ("" if not): migrating then would leave hooks that keep
    writing the old layout. Run from the brain's own .brain/, there is nothing to compare."""
    if paths.DEPLOYED and paths.ROOT.resolve() == brain.resolve():
        return ""
    have, new = update.installed(brain).get("version", ""), runningVersion()
    if not isinstance(manifest.read(brain).get("files"), dict):
        return "its .brain/ was deployed before the manifest (0.3)"
    if update.parse(have) < update.parse(new):
        return f"its .brain/ is {have or 'unknown'}, this code is {new}"
    return ""


def run(brain: Path, preview: bool) -> int:
    fmt = manifest.brainFormat(brain)
    if fmt > manifest.FORMAT:
        print(f"error: brain data format {fmt} is newer than this code knows ({manifest.FORMAT}); update brainDev first")
        return 1
    if not pending(brain):
        print(f"brain data format {fmt}: nothing to migrate")
        return 0
    why = oldRuntime(brain)
    first = f"run `python <brainDev>/runtime/brain.py deploy {brain}` first"
    if preview:
        print("\n".join(planLines(brain)))
        print("preview only: nothing was changed. Run `brain migrate` to apply (a full backup is made first).")
        if why:
            print(f"note: {why}; {first}.")
        return 0
    if why:
        print(f"error: {why}. Nothing was changed; {first}, then migrate.")
        return 1
    try:
        with lock.held(brain, "cards", wait=10):  # no session start archives cards meanwhile
            return applyAll(brain)
    except lock.Busy:
        print("error: another brain command or a session start is working on this brain; try again in a minute.")
        return 1


def applyAll(brain: Path) -> int:
    print(f"backup: {update.backup(brain)}", flush=True)
    left = 0
    for step in pending(brain):
        name = step.__name__.rsplit(".", 1)[1]
        print(f"step {name}: {step.TITLE}")
        changes, trash = step.plan(brain), trashDir(brain)
        for c in changes:
            print(f"  {c.line(brain)}", flush=True)
            left += c.kind == "note"
            try:
                apply(brain, c, trash)
            except (OSError, fsUtil.WriteRefused) as e:
                print(f"error: {e}\nstopped; the format stays {manifest.brainFormat(brain)}. Nothing is lost: fix the "
                      f"cause and run `brain migrate` again (done changes are skipped), or `brain rollback --all`.",
                      file=sys.stderr)
                return 1
        setFormat(brain, step.TO)
        print(f"step {name} done: format {step.TO}")
    if left:
        print(f"{left} 'leave' lines above need you (nothing was lost; merge or move them by hand).")
    return 0
