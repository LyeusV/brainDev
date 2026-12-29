"""brain deploy: install or update a brain's system files from brainDev (run from brainDev only).

Deploy owns: MANAGED_FILES, brain-* skills, .brain/README.md and the whole
runtime folder (<brain>/.brain/, a copy of brainDev/runtime/ without __pycache__). Files listed in the manifest
that the source no longer has are removed; other files in those folders were never shipped (strays): left, or
moved to trash/ when the brain has no manifest yet. Notes and memory are never touched.
.brain/manifest.json records the data format and the sha256 of every owned file; an owned file changed in the
brain since the last deploy is copied to trash/ first (install/manifest.py; without a manifest: every managed file
that differs). The user block of AGENTS.md
(between its user rules markers) is the user's: deploy keeps it exactly (install/userBlock.py). In the agents' hook files
only brain's own entries are changed (clients/agents.py).
All or nothing (install/swap.py): first everything is worked out and looked at, a locked or read-only file stops it before
the backup and before any change; then all files are written, brain.py first (it can start a new update when the others are
half old, half new) and version.txt last. An update that was killed can just be run again; it keeps the backup of the
first try (update.unfinished).
"""

import contextlib
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from clients import agents, link as links
from core import features, fsUtil, lock, paths, settings
from doctor import doctor
from install import manifest, obsidian, pathSetup, swap, update, userBlock
from sync import sync
from undo import journal

DEV_ROOT = paths.ROOT
TEMPLATE = DEV_ROOT / "template"
SOURCE = paths.RUNTIME  # brainDev/runtime/, copied to <brain>/.brain/
SKILLS = DEV_ROOT / "skills"
SKILLS_TARGETS = [Path(".claude") / "skills", Path(".agents") / "skills"]  # Claude; Codex + Antigravity
SKILL_PREFIX = "brain-"  # deploy owns only these skill folders; other skills are the user's
RUNTIME_DIR = paths.RUNTIME_DIR
SHIPPED_SUFFIXES = {".py", ".cmd"}  # nothing else under runtime/ is copied (editor backups, .env ...)
SHIPPED_NAMES = {"brain", "Dockerfile", "compose.yaml", "env.brainWeb.example"}  # launcher; server image
WEB_STATIC = ("web", "static")  # the web page: its .html, .css, .js and .json files are copied too
WEB_SUFFIXES = {".html", ".css", ".js", ".json", ".svg", ".png", ".ico", ".webmanifest", ".woff2"}  # the built page
README = "README.md"  # brainDev's README goes to <brain>/.brain/README.md (AGENTS.md points there)
TRIAL_MARK = ".brainTrial"  # marks a trial copy, so a re-run may replace it
IGNORE_FILE = ".ignore"  # ripgrep (agent search) skips these; user lines are kept
IGNORE_LINES = ["private/", "trash/", "inbox/.raw/", ".bt*.tmp"]  # .bt*.tmp: temp file of an interrupted write (fsUtil)
ATTR_FILE = ".gitattributes"  # git sync: notes stay LF on every PC; user lines are kept
ATTR_LINES = ["* text=auto eol=lf", "*.cmd text eol=crlf", "*.bat text eol=crlf", "*.ps1 text eol=crlf",
              ".brain/brain text eol=lf"]
OLD_LINES = {ATTR_FILE: ["diary/** merge=union", "plans/** merge=union"]}  # until 0.21.0; brain sync merges by item now
MERGED = {IGNORE_FILE: IGNORE_LINES, ATTR_FILE: ATTR_LINES}  # the user's files: deploy only adds missing lines
# Files deploy owns in the brain (brain path: source). Do not edit them in the brain (AGENTS.md: only its
# user block); personal Claude settings go to .claude/settings.local.json.
STATE = {f"{RUNTIME_DIR}/{update.VERSION_FILE}", f"{RUNTIME_DIR}/{manifest.FILE}"}  # deploy's own records
SEEDS = ["memory/*.md", "knowledge/index.md"]  # added when missing (older brains), never replaced
MANAGED_FILES = {
    "AGENTS.md": TEMPLATE / "AGENTS.md",
    "CLAUDE.md": TEMPLATE / "CLAUDE.md",
}


def gitCommit() -> str:
    if not (DEV_ROOT / ".git").exists():  # a release: git would look in the folders above it
        return "release"
    try:
        out = subprocess.run(
            ["git", "-C", str(DEV_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def sourceVersion() -> str:
    return (DEV_ROOT / "VERSION").read_text(encoding="utf-8").strip()


def wanted(target: Path) -> dict[str, bytes | None]:
    """Every file deploy owns in this brain and its new content (None: remove)."""
    files: dict[str, bytes | None] = {name: src.read_bytes() for name, src in MANAGED_FILES.items()}
    agentsFile = target / userBlock.FILE  # its user block is kept as it is
    files[userBlock.FILE] = userBlock.merge(files[userBlock.FILE], agentsFile.read_bytes() if agentsFile.is_file() else None)
    listed = manifestFiles(target)
    for rel in present(target):  # deployed before (in the manifest) and no longer in the source: removed
        if rel in listed:
            files[rel] = None
    for skill in (s for s in SKILLS.iterdir() if s.is_dir() and s.name.startswith(SKILL_PREFIX)):
        for f in (f for f in skill.rglob("*") if f.is_file()):
            for rel in SKILLS_TARGETS:
                files[f"{rel.as_posix()}/{skill.name}/{f.relative_to(skill).as_posix()}"] = f.read_bytes()
    for f in SOURCE.rglob("*"):  # the whole runtime tree, subfolders included
        rel = f.relative_to(SOURCE).parts
        web = rel[:2] == WEB_STATIC and f.suffix in WEB_SUFFIXES
        if f.is_file() and (f.suffix in SHIPPED_SUFFIXES or f.name in SHIPPED_NAMES or web) and "__pycache__" not in rel:
            files[f"{RUNTIME_DIR}/{f.relative_to(SOURCE).as_posix()}"] = f.read_bytes()
    files[f"{RUNTIME_DIR}/{README}"] = (DEV_ROOT / README).read_bytes()  # what brain does: agents read it on demand
    for state in STATE:  # always rewritten
        files.pop(state, None)
    return files


def shared(target: Path) -> dict[str, bytes | None]:
    """The user's own files brain keeps something in, and the note templates: path -> new content (install/, clients/). Not in
    the manifest's `files`: a change of the user in them is no change of ours."""
    return {**{rel: text.encode("utf-8") for rel, text in agents.brainFiles(target).items()},
            **mergedFiles(target), **obsidian.pending(target), **skeleton(target)}


def manifestFiles(target: Path) -> set[str]:
    """Files the last deploy wrote (manifest `files`); empty without a manifest."""
    known = manifest.read(target).get("files")
    return set(known) if isinstance(known, dict) else set()


def present(target: Path) -> list[str]:
    """Files now in the folders deploy owns (brain-* skill folders, .brain/); caches, temp files of a killed update (tidy) and
    this computer's brain.exe left out."""
    out = []
    for pattern in [f"{rel.as_posix()}/{SKILL_PREFIX}*" for rel in SKILLS_TARGETS] + [RUNTIME_DIR]:
        for old in target.glob(pattern):
            for f in ([old] if old.is_file() else old.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and f.name != pathSetup.EXE and not fsUtil.isTemp(f):
                    out.append(f.relative_to(target).as_posix())
    return sorted(out)


def strays(target: Path, files: dict[str, bytes | None]) -> list[str]:
    """Files in the owned folders that deploy never shipped (not in the source, not in the manifest): a user's own
    skill or note there, or old runtime files of a brain without a manifest. Never deleted: deploy moves them to
    trash/ (K17) when there is no manifest (an old brain: almost always old runtime files), else leaves them."""
    return [rel for rel in present(target) if rel not in files and rel not in STATE]


def unmanifested(target: Path, files: dict[str, bytes | None]) -> list[str]:
    """Without a manifest (it was lost): MANAGED_FILES whose text (AGENTS.md: without the user block) is not the new one;
    nobody knows who changed them, so they are kept."""
    if manifestFiles(target):
        return []
    return [rel for rel in MANAGED_FILES if (target / rel).is_file()
            and manifest.digest(rel, (target / rel).read_bytes()) != manifest.digest(rel, files[rel])]


def templates() -> dict[str, bytes]:
    return {f"templates/{f.name}": f.read_bytes() for f in sorted((TEMPLATE / "templates").iterdir()) if f.suffix in (".md", ".json")}


def skeleton(target: Path) -> dict[str, bytes | None]:
    """Template files to write: missing folders (.gitkeep), missing seed files (SEEDS) and note templates that are missing
    or still as an earlier deploy wrote them (manifest `templates`; None: gone from this version). A template the user
    changed is never touched."""
    out: dict[str, bytes | None] = {}
    for f in TEMPLATE.rglob(".gitkeep"):
        rel = f.relative_to(TEMPLATE)
        if not (target / rel.parent).is_dir():
            out[rel.as_posix()] = b""
    for pattern in SEEDS:
        for f in TEMPLATE.glob(pattern):
            rel = f.relative_to(TEMPLATE).as_posix()
            if not (target / rel).exists():
                out[rel] = f.read_bytes()
    new, written = templates(), manifest.templates(target)
    for rel in sorted({*new, *written}):
        dst, content = target / rel, new.get(rel)
        if not dst.is_file():
            if content is not None:
                out[rel] = content
        elif (have := manifest.digest(rel, dst.read_bytes())) == written.get(rel) \
                and (content is None or manifest.digest(rel, content) != have):
            out[rel] = content
    return out


def templateHashes(target: Path, writing: dict[str, bytes | None]) -> dict[str, str]:
    """For the manifest: each template's hash as shipped (now, or by the deploy that wrote it)."""
    old, out = manifest.templates(target), {}
    for rel, content in templates().items():
        have = writing[rel] if rel in writing else (target / rel).read_bytes() if (target / rel).is_file() else None
        same = have is not None and manifest.digest(rel, have) == manifest.digest(rel, content)
        if same or rel in old:
            out[rel] = manifest.digest(rel, content) if same else old[rel]
    return out


def merged(target: Path) -> dict[str, list[str]]:
    """MERGED; in a synced brain also the lines of sync in .gitignore (it wrote them when sync was set up)."""
    synced = set(sync.IGNORE_LINES) & set(_lines(target, ".gitignore"))
    return {**MERGED, **({".gitignore": sync.IGNORE_LINES} if synced else {})}


def _text(file: Path) -> str:
    """A merged() file; bytes that are not UTF-8 (another program's code page) survive reading and writing it."""
    return file.read_bytes().decode("utf-8-sig", errors="surrogateescape") if file.is_file() else ""


def _lines(target: Path, name: str) -> list[str]:
    return [line.strip() for line in _text(target / name).splitlines()]


def attrConflicts(target: Path, name: str = ATTR_FILE) -> list[tuple[str, str]]:
    """(our line, the user's line) where the user's .gitattributes sets the same pattern otherwise: ours is skipped."""
    if name != ATTR_FILE:
        return []
    have = _lines(target, name)
    out = []
    for ours in MERGED[name]:
        if ours in have:
            continue
        pattern = ours.split()[0]
        if user := next((line for line in have if line.split()[:1] == [pattern]), None):
            out.append((ours, user))
    return out


def oldLines(target: Path, name: str) -> list[str]:
    """Lines an earlier version added that must go."""
    return [line for line in OLD_LINES.get(name, []) if line in _lines(target, name)]


def missingLines(target: Path, name: str = IGNORE_FILE) -> list[str]:
    """Lines of MERGED[name] the brain's file lacks (whole lines, spaces at the ends ignored), without the
    .gitattributes lines whose pattern the user already set (attrConflicts)."""
    have, skip = set(_lines(target, name)), {ours for ours, _ in attrConflicts(target, name)}
    return [line for line in merged(target)[name] if line not in have and line not in skip]


def mergedFiles(target: Path) -> dict[str, bytes]:
    """The merged() files that need a change: name -> new content; the user's own lines stay as they are. Missing lines are
    appended. .gitattributes (a later line wins): inserted right after the last of our lines already there, else before
    the user's lines (after leading comments), so every user line below keeps winning."""
    out = {}
    for name in merged(target):
        f, old, missing = target / name, oldLines(target, name), missingLines(target, name)
        if not old and not missing:
            continue
        lines = [x for x in _text(f).splitlines(keepends=True) if x.strip() not in old]
        at = len(lines)
        if name == ATTR_FILE:
            ours = [i for i, line in enumerate(lines) if line.strip() in MERGED[name]]
            at = ours[-1] + 1 if ours else next((i for i, line in enumerate(lines)
                                                 if line.strip() and not line.lstrip().startswith("#")), len(lines))
        if missing and at and not lines[at - 1].endswith("\n"):
            lines[at - 1] += "\n"
        out[name] = fsUtil.sameStyle(f, "".join(lines[:at] + [line + "\n" for line in missing] + lines[at:])
                                      .encode("utf-8", errors="surrogateescape"))
    return out


def brokenBlock(target: Path) -> bool:
    f = target / userBlock.FILE
    return f.is_file() and userBlock.broken(f.read_bytes())


def toKeep(target: Path, files: dict[str, bytes | None]) -> list[str]:
    """Files to copy to trash/ before deploy writes: changed in the brain, AGENTS.md with broken markers, a hook file that
    cannot be read as one."""
    rels = manifest.localChanges(target, files) + unmanifested(target, files) + agents.unreadable(target)
    return rels + [userBlock.FILE] if brokenBlock(target) and userBlock.FILE not in rels else rels


def changes(target: Path) -> list[str]:
    """Deploy plan: lines like 'update AGENTS.md', 'add ...', 'remove ...'."""
    out = [f"{'update' if (target / n).is_file() else 'add'} {n} (+ {' '.join(m) if n == IGNORE_FILE else '; '.join(m)})"
           for n in merged(target) if (m := missingLines(target, n))]
    out += [f"update {n} (- {'; '.join(old)})" for n in MERGED if (old := oldLines(target, n))]
    out += [f"skip {ATTR_FILE} line '{ours}' (your line '{user}' sets the same pattern)"
            for ours, user in attrConflicts(target)]
    out += [f"update {rel} (brain keys only)" for rel in obsidian.pending(target)]
    out += [f"{'update' if (target / rel).exists() else 'add'} {rel} (brain's hooks only)" for rel in agents.outdated(target)]
    out += [f"{'remove' if new is None else 'update' if (target / rel).exists() else 'add'} {rel}" for rel, new in skeleton(target).items()]
    files = wanted(target)
    out += [f"keep {rel} (changed in the brain; a copy goes to trash/)" for rel in manifest.localChanges(target, files)]
    out += [f"keep {rel} (no manifest; a copy goes to trash/)" for rel in unmanifested(target, files)]
    noManifest = not manifestFiles(target)
    out += [f"trash {rel} (not shipped by deploy; moved to trash/)" if noManifest else
            f"leave {rel} (not shipped by deploy; deploy does not touch it)" for rel in strays(target, files)]
    out += [f"keep {rel} (cannot be read; a copy goes to trash/)" for rel in agents.unreadable(target)]
    if brokenBlock(target):
        out.append(f"keep {userBlock.FILE} (user rules markers broken; a copy goes to trash/, the block starts empty)")
    for name, content in sorted(files.items()):
        dst = target / name
        if content is None:
            out.append(f"remove {name}")
        elif not dst.is_file():
            out.append(f"add {name}")
        elif dst.read_bytes() != content:
            out.append(f"update {name}")
    return out


def deploy(target: Path, check: bool = False, makeBackup: bool = True) -> list[str]:
    """Returns the trash/ copies of owned files that were changed in the brain. One deploy at a time per brain."""
    try:
        with lock.held(target, "deploy", wait=10), journal.others(target, "update"):  # no session's work (brain undo)
            return deployLocked(target, check, makeBackup)
    except lock.Busy:
        sys.exit(f"error: another deploy of {target} is running; try again in a minute.")
    except swap.Blocked as e:
        sys.exit(f"error: brain was not updated: {e}. Notes are untouched. Close the program that uses the file (or make the file "
                 "writable), then run it again.")


def deployLocked(target: Path, check: bool, makeBackup: bool) -> list[str]:
    if not paths.isBrain(target):
        sys.exit(f"error: {target} is not a brain (needs AGENTS.md and memory/). Use init first.")
    have, new = update.installed(target).get("version", "none"), sourceVersion()
    print(f"version: {have} -> {new}")
    fmt = manifest.brainFormat(target)
    if fmt > manifest.FORMAT:
        print(f"warning: brain data format {fmt} is newer than this brainDev knows ({manifest.FORMAT}); update brainDev first")
    if fmt < manifest.FORMAT:
        sys.exit(f"error: this brain is from before the first release (data format {fmt}, now {manifest.FORMAT}); it cannot be "
                 "updated. Copy your notes out if you need them, then: brain delete, and a new brain with init.")
    try:
        work = planned(target, new, fmt)
    except OSError as e:
        raise swap.Blocked(f"{e.filename} could not be read ({e.strerror})") from None
    if check:
        print("\n".join(work.plan) if work.plan else "no file changes")
        return []
    if not any(not line.startswith(("leave ", "skip ")) for line in work.plan) and have == new and manifest.read(target).get("version") == new and manifestFiles(target) and not update.unfinished(target):
        print("already up to date")
        update.finished(target)
        return []
    swap.check(target, work.everything)
    saved = update.unfinished(target)
    if makeBackup:
        print(f"backup: {saved or update.backup(target)}" + (" (made before the update that was cut short)" if saved else ""))
        update.begun(target)
    try:
        with noSync(target):
            keepOff(target, have)  # before the files: killed in between, the version no longer tells it
            for tries in range(5, 0, -1):  # the backup took a while, sync, an agent or the user may have written: worked out anew from what is there now
                try:
                    kept = replaceFiles(target, new, fmt)
                    break
                except swap.Changed as e:
                    if tries == 1:
                        raise swap.Blocked(f"{e} is being changed by another program all the time") from None
    except swap.Blocked as e:
        if not e.mixed and not saved:
            update.finished(target)  # everything is as it was: not a mix that an earlier try left
        raise
    tidy(target)
    update.finished(target)
    print(f"{len(work.plan)} files changed; deployed {new} to {target}")
    tell(lambda: "\n".join(links.refresh(target)))
    restartPrograms(target)
    return kept


class Work(NamedTuple):
    plan: list[str]
    everything: dict[str, bytes | None]  # path -> new content, None: remove
    keep: list[str]  # a copy goes to trash/ first
    loose: list[str]  # not shipped by deploy
    files: dict[str, bytes | None]  # those of everything that deploy owns
    noManifest: bool


def planned(target: Path, new: str, fmt: int) -> Work:
    """What a deploy of version new does to the files as they are now."""
    plan = changes(target)
    files, others = wanted(target), shared(target)
    loose = strays(target, files)
    if noManifest := not manifestFiles(target):
        files |= dict.fromkeys(loose)
    keep = toKeep(target, files) + (loose if noManifest else [])
    stamp = f"version: {new}\ndeployed: {datetime.now():%Y-%m-%d %H:%M}\ncommit: {gitCommit()}\n"
    everything = {**files, **others,
                  f"{RUNTIME_DIR}/{manifest.FILE}": manifest.content(new, {n: c for n, c in files.items() if c is not None},
                                                                     max(fmt, manifest.FORMAT), templateHashes(target, others)),
                  f"{RUNTIME_DIR}/{update.VERSION_FILE}": stamp.encode()}
    return Work(plan, everything, keep, loose, files, noManifest)


def replaceFiles(target: Path, new: str, fmt: int) -> list[str]:
    """Works everything out from the files as they are now and writes it; the trash/ copies made before. swap.Changed: a file was
    written by another program meanwhile, nothing was changed (a copy in trash/ may stay)."""
    try:
        names = planned(target, new, fmt).everything
        seen = {rel: swap.current(target / rel) for rel in names}
        work = planned(target, new, fmt)  # after seen: made from that, or from something newer (then write finds the difference)
        if work.everything.keys() - seen.keys():
            raise swap.Changed("the brain")
        broken = brokenBlock(target)
    except OSError as e:
        raise swap.Blocked(f"{e.filename} could not be read ({e.strerror})") from None
    swap.check(target, work.everything)
    try:
        kept = manifest.keep(target, work.keep)
    except OSError as e:
        raise swap.Blocked(f"trash/ could not be written ({e})") from None
    conflicts = attrConflicts(target)
    # the manifest before version.txt: a kill between them leaves "not up to date"
    swap.write(target, work.everything, {f"{RUNTIME_DIR}/brain.py": -1, f"{RUNTIME_DIR}/{manifest.FILE}": 1,
                                         f"{RUNTIME_DIR}/{update.VERSION_FILE}": 2}, seen)
    for copy in kept:
        rel = copy.split('/', 2)[2]
        if rel in work.loose:
            print(f"warning: {rel} was not shipped by deploy (old file or your own); moved to {copy}")
        elif rel not in work.files:
            print(f"warning: {rel} could not be read and was written anew; the old one is in {copy}")
        elif rel == userBlock.FILE and broken:
            print(f"warning: {rel}: the user rules markers were broken (missing, doubled or out of order); "
                  f"your version is in {copy}. Copy your rules back between the markers.")
        else:
            move = " Move your own lines into its user rules block." if rel == userBlock.FILE else ""
            print(f"warning: {rel} was changed in the brain; your version is in {copy}.{move} "
                  f"Personal rules belong in the user rules block of {userBlock.FILE} or in memory/rules.md.")
    for rel in work.loose if not work.noManifest else ():
        print(f"note: {rel} was not shipped by deploy; left as it is (own skills: a name without `{SKILL_PREFIX}`)")
    for ours, user in conflicts:
        print(f"note: {ATTR_FILE}: '{ours}' not added, your line '{user}' sets the same pattern (yours is kept)")
    return kept


@contextlib.contextmanager
def noSync(target: Path):
    """No sync turn in here: it would send the other machine files of two versions. A turn that takes long (a slow line) is not
    waited for: the next one sends the rest."""
    with contextlib.ExitStack() as stack:
        if sync.enabled(target):
            with contextlib.suppress(lock.Busy):
                stack.enter_context(sync.held(target, 30))
        yield


def keepOff(target: Path, have: str) -> None:
    """Until 0.36 the panel was off unless it was switched on, and off left no word in settings.json. Panels are there and no word: it was
    switched off by the user, so it stays off. With sync the choice is written in any case: another computer that updates later must not take
    panels made since for old ones."""
    try:
        if have == "none" or update.parse(have) >= update.parse("0.37.0"):
            return
        found = settings.load(target)
        chosen = (found or {}).get(features.KEY)
        if found is None or isinstance(chosen, dict) and "panel" in chosen:
            return
        old = any((target / "panels").glob("*.md"))
        if old or sync.enabled(target):
            settings.put(target, features.KEY, {**(chosen if isinstance(chosen, dict) else {}), "panel": not old})
    except (OSError, ValueError, settings.SettingsError) as e:
        print(f"note: the panel is on from now on; off: brain feature off panel ({e})")


def tidy(target: Path) -> None:
    """Caches of removed modules, empty folders of removed files, temp files of a killed update in the folders only deploy writes
    to, the copy of a killed rollback; the launcher can be run (a release archive lost that)."""
    if not paths.rollingBack(target):
        shutil.rmtree(fsUtil.longPath(target / paths.ROLLING), ignore_errors=True)
    for name in (RUNTIME_DIR, ".claude", ".codex", ".agents", ".obsidian"):
        for temp in filter(fsUtil.isTemp, fsUtil.walkFiles(target / name)):
            with contextlib.suppress(OSError):  # brain doctor --fix takes it later
                fsUtil.removeTemp(temp)
    launcher = target / RUNTIME_DIR / "brain"
    if os.name == "posix" and launcher.is_file():
        launcher.chmod(launcher.stat().st_mode | 0o111)
    for cache in sorted((target / RUNTIME_DIR).rglob("__pycache__")):
        if not any(cache.parent.glob("*.py")):
            shutil.rmtree(cache, ignore_errors=True)
    for rel in [*SKILLS_TARGETS, Path(RUNTIME_DIR)]:
        for d in sorted((target / rel).rglob("*"), reverse=True):
            if d.is_dir() and not any(d.iterdir()):
                with contextlib.suppress(OSError):  # open in a program: the next update takes it
                    d.rmdir()


def restartPrograms(target: Path) -> None:
    """The capture listener and the sync service of this brain run the old code until they are restarted; an open web page is the
    user's. A brain on the PATH since before 0.26.0 gets its brain.exe."""
    from capture import hotkey  # noqa: PLC0415
    from sync import service as syncService  # noqa: PLC0415
    from web import control  # noqa: PLC0415
    tell(lambda: hotkey.restartIfRunning(target))
    tell(lambda: syncService.restart(target))
    tell(lambda: pathSetup.refresh(target / RUNTIME_DIR))
    tell(lambda: "brain web is open and still runs the old code: stop it (Ctrl+C or brain web --stop) and start it again"
         if control.state(control.readRunning(control.stateDir(target))) == "running" else None)


def tell(step: Callable[[], str | None]) -> None:
    """One step after the files are in place; when it fails the update is still done."""
    try:
        note = step()
    except Exception as e:
        note = f"note: the files are in place, but a step after it failed ({type(e).__name__}: {e}); see brain doctor"
    if note:
        print(note)


def trial(target: Path, folder: Path | None, keep: bool) -> None:
    """Deploy into a copy of the brain and check it; the real brain is not touched. The copy has no .git: neither this
    run nor an agent that opens a kept copy may sync it with the brain's repo."""
    os.environ["BRAIN_NO_SYNC"] = "1"  # nor a sync service for it
    if not paths.isBrain(target):
        sys.exit(f"error: {target} is not a brain.")
    folder = (folder or target.parent / "testBrain").resolve()
    if folder == target or target in folder.parents or DEV_ROOT == folder or DEV_ROOT in folder.parents:
        sys.exit("error: trial folder must be outside the brain and brainDev.")
    if folder.exists():
        if not (folder / TRIAL_MARK).is_file():
            sys.exit(f"error: {folder} exists and is not a trial copy; give another folder.")
        shutil.rmtree(fsUtil.longPath(folder), **fsUtil.RMTREE_READONLY)  # a git brain: read-only objects
    if links := update.copyBrain(target, folder, skip=("__pycache__", ".git")):
        print(f"note: links are not in the copy: {', '.join(links[:5])}")
    fsUtil.atomicWrite(folder / TRIAL_MARK, f"trial copy of {target}\n", root=folder)
    print(f"trial copy: {folder}")
    others = set(shared(folder))  # the user's files deploy may change its part of
    kept = deploy(folder, makeBackup=False)
    problems = []
    system = {*wanted(folder), *kept, *STATE, TRIAL_MARK, *others}
    for f in (f for f in folder.rglob("*") if f.is_file()):
        rel = f.relative_to(folder).as_posix()
        if rel in system or rel.startswith(f"{RUNTIME_DIR}/") or "__pycache__" in f.parts:
            continue
        orig = target / rel
        if not orig.is_file() or orig.read_bytes() != f.read_bytes():
            problems.append(f"note changed: {rel}")
    if update.installed(folder).get("version") != sourceVersion():
        problems.append("version.txt does not show the new version")
    # hooks hide crashes from the agent, not from the trial; no background jobs (the trial copy is deleted next)
    env = {**os.environ, "BRAIN_HOOK_RAISE": "1", "BRAIN_NO_BACKGROUND": "1"}
    env.pop("BRAIN_SKIP", None)
    ctx = subprocess.run([sys.executable, "-I", str(folder / RUNTIME_DIR / "hooks" / "sessionStart.py")], cwd=folder,
                         input="{}", capture_output=True, text=True, encoding="utf-8", env=env,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if ctx.returncode != 0 or "# brain context" not in ctx.stdout:
        problems.append(f"hooks/sessionStart.py failed: {ctx.stderr.strip()[-300:]}")
    for hook in ("stop.py", "preToolUse.py", "userPrompt.py"):  # their own import chains; must exit 0 with empty input
        r = subprocess.run([sys.executable, "-I", str(folder / RUNTIME_DIR / "hooks" / hook)], cwd=folder, input="{}",
                           capture_output=True, text=True, encoding="utf-8", env=env,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            problems.append(f"hooks/{hook} failed (exit {r.returncode}): {r.stderr.strip()[-300:]}")
    problems += [f"doctor: {msg}" for level, msg in doctor.check(folder) if level == "error"]
    print("\n".join(problems) if problems else "trial ok: notes unchanged, version, context and doctor work")
    if keep:
        print(f"kept {folder}: open it in your agent to test; delete the folder when done.")
    else:
        shutil.rmtree(fsUtil.longPath(folder), **fsUtil.RMTREE_READONLY)  # a git brain: read-only objects
        print("trial copy deleted")
    if problems:
        sys.exit(1)
