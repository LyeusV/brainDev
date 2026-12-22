"""brain deploy: install or update a brain's system files from brainDev (run from brainDev only).

Deploy owns: MANAGED_FILES, the generated Codex/Antigravity hook files, brain-* skills, .brain/README.md and the whole
runtime folder (<brain>/.brain/, a copy of brainDev/runtime/ without __pycache__). Files listed in the manifest
that the source no longer has are removed; other files in those folders were never shipped (strays): left, or
moved to trash/ when the brain has no manifest yet. Notes and memory are never touched.
.brain/manifest.json records the data format and the sha256 of every owned file; an owned file changed in the
brain since the last deploy is copied to trash/ first (install/manifest.py; without a manifest: every managed file
that differs). The user block of AGENTS.md
(between its user rules markers) is the user's: deploy keeps it exactly (install/userBlock.py).
"""

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from clients import agents
from core import fsUtil, lock, paths
from doctor import doctor
from install import manifest, obsidian, update, userBlock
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
            capture_output=True, text=True, check=True,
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
    # Codex and Antigravity hooks need absolute paths, so they are generated for this brain.
    files.update({name: text.encode("utf-8") for name, text in agents.brainFiles(target).items()})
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
    files.pop(f"{RUNTIME_DIR}/{update.VERSION_FILE}", None)  # always rewritten, compared by version
    files.pop(f"{RUNTIME_DIR}/{manifest.FILE}", None)  # always rewritten, describes the others
    return files


def manifestFiles(target: Path) -> set[str]:
    """Files the last deploy wrote (manifest `files`); empty without a manifest."""
    known = manifest.read(target).get("files")
    return set(known) if isinstance(known, dict) else set()


def present(target: Path) -> list[str]:
    """Files now in the folders deploy owns (brain-* skill folders, .brain/), caches left out."""
    out = []
    for pattern in [f"{rel.as_posix()}/{SKILL_PREFIX}*" for rel in SKILLS_TARGETS] + [RUNTIME_DIR]:
        for old in target.glob(pattern):
            for f in ([old] if old.is_file() else old.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    out.append(f.relative_to(target).as_posix())
    return sorted(out)


def strays(target: Path, files: dict[str, bytes | None]) -> list[str]:
    """Files in the owned folders that deploy never shipped (not in the source, not in the manifest): a user's own
    skill or note there, or old runtime files of a brain without a manifest. Never deleted: deploy moves them to
    trash/ (K17) when there is no manifest (an old brain: almost always old runtime files), else leaves them."""
    skip = {f"{RUNTIME_DIR}/{update.VERSION_FILE}", f"{RUNTIME_DIR}/{manifest.FILE}"}
    return [rel for rel in present(target) if rel not in files and rel not in skip]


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


def templateHashes(target: Path) -> dict[str, str]:
    """For the manifest, after the templates were written: each one's hash as shipped (now, or by the deploy that wrote it)."""
    old, out = manifest.templates(target), {}
    for rel, content in templates().items():
        same = (target / rel).is_file() and manifest.digest(rel, (target / rel).read_bytes()) == manifest.digest(rel, content)
        if same or rel in old:
            out[rel] = manifest.digest(rel, content) if same else old[rel]
    return out


def _lines(target: Path, name: str) -> list[str]:
    f = target / name
    return [line.strip() for line in fsUtil.readText(f).splitlines()] if f.is_file() else []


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
    return [line for line in MERGED[name] if line not in have and line not in skip]


def ensureMerged(target: Path) -> list[str]:
    """Add the missing lines of each MERGED file; the user's own lines stay as they are. .ignore: appended.
    .gitattributes (a later line wins): inserted right after the last of our lines already there, else before
    the user's lines (after leading comments), so every user line below keeps winning. Returns notes on skipped
    .gitattributes lines."""
    for name in MERGED:
        if old := oldLines(target, name):
            text = fsUtil.readText(target / name).splitlines(keepends=True)
            fsUtil.atomicWrite(target / name, "".join(x for x in text if x.strip() not in old), root=target, keepNewlines=True)
        if not (missing := missingLines(target, name)):
            continue
        f = target / name
        text = fsUtil.readText(f) if f.is_file() else ""
        if name == ATTR_FILE and text.strip():
            lines = text.splitlines(keepends=True)
            ours = [i for i, line in enumerate(lines) if line.strip() in MERGED[name]]
            at = ours[-1] + 1 if ours else next((i for i, line in enumerate(lines)
                                                  if line.strip() and not line.lstrip().startswith("#")), len(lines))
            if at and not lines[at - 1].endswith("\n"):
                lines[at - 1] += "\n"
            text = "".join(lines[:at] + [line + "\n" for line in missing] + lines[at:])
        else:
            text = text + ("\n" if text and not text.endswith("\n") else "") + "\n".join(missing) + "\n"
        fsUtil.atomicWrite(f, text, root=target, keepNewlines=True)
    return [f"note: {ATTR_FILE}: '{ours}' not added, your line '{user}' sets the same pattern (yours is kept)"
            for ours, user in attrConflicts(target)]


def brokenBlock(target: Path) -> bool:
    f = target / userBlock.FILE
    return f.is_file() and userBlock.broken(f.read_bytes())


def toKeep(target: Path, files: dict[str, bytes | None]) -> list[str]:
    """Owned files to copy to trash/ before deploy writes: changed in the brain, or AGENTS.md with broken markers."""
    rels = manifest.localChanges(target, files) + unmanifested(target, files)
    return rels + [userBlock.FILE] if brokenBlock(target) and userBlock.FILE not in rels else rels


def changes(target: Path) -> list[str]:
    """Deploy plan: lines like 'update AGENTS.md', 'add ...', 'remove ...'."""
    out = [f"{'update' if (target / n).is_file() else 'add'} {n} (+ {' '.join(m) if n == IGNORE_FILE else '; '.join(m)})"
           for n in MERGED if (m := missingLines(target, n))]
    out += [f"update {n} (- {'; '.join(old)})" for n in MERGED if (old := oldLines(target, n))]
    out += [f"skip {ATTR_FILE} line '{ours}' (your line '{user}' sets the same pattern)"
            for ours, user in attrConflicts(target)]
    out += [f"update {obsidian.FOLDER}/{name} (brain keys only)" for name in obsidian.pending(target)]
    out += [f"{'remove' if new is None else 'update' if (target / rel).exists() else 'add'} {rel}" for rel, new in skeleton(target).items()]
    files = wanted(target)
    out += [f"keep {rel} (changed in the brain; a copy goes to trash/)" for rel in manifest.localChanges(target, files)]
    out += [f"keep {rel} (no manifest; a copy goes to trash/)" for rel in unmanifested(target, files)]
    noManifest = not manifestFiles(target)
    out += [f"trash {rel} (not shipped by deploy; moved to trash/)" if noManifest else
            f"leave {rel} (not shipped by deploy; deploy does not touch it)" for rel in strays(target, files)]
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


def deployLocked(target: Path, check: bool, makeBackup: bool) -> list[str]:
    if not paths.isBrain(target):
        sys.exit(f"error: {target} is not a brain (needs AGENTS.md and memory/). Use init first.")
    have, new = update.installed(target).get("version", "none"), sourceVersion()
    plan = changes(target)
    print(f"version: {have} -> {new}")
    fmt = manifest.brainFormat(target)
    if fmt > manifest.FORMAT:
        print(f"warning: brain data format {fmt} is newer than this brainDev knows ({manifest.FORMAT}); update brainDev first")
    if fmt < manifest.FORMAT:
        sys.exit(f"error: this brain is from before the first release (data format {fmt}, now {manifest.FORMAT}); it cannot be "
                 "updated. Copy your notes out if you need them, then: brain delete, and a new brain with init.")
    if check:
        print("\n".join(plan) if plan else "no file changes")
        return []
    if not plan and have == new and manifest.read(target).get("version") == new and manifestFiles(target):
        print("already up to date")
        return []
    if makeBackup:
        print(f"backup: {update.backup(target)}")
    fmt = max(fmt, manifest.FORMAT)
    files = wanted(target)
    broken = brokenBlock(target)
    noManifest = not manifestFiles(target)
    loose = strays(target, files)
    kept = manifest.keep(target, toKeep(target, files) + (loose if noManifest else []))
    for copy in kept:
        rel = copy.split('/', 2)[2]
        if rel in loose:
            continue
        if rel == userBlock.FILE and broken:
            print(f"warning: {rel}: the user rules markers were broken (missing, doubled or out of order); "
                  f"your version is in {copy}. Copy your rules back between the markers.")
        else:
            move = " Move your own lines into its user rules block." if rel == userBlock.FILE else ""
            print(f"warning: {rel} was changed in the brain; your version is in {copy}.{move} "
                  f"Personal rules belong in the user rules block of {userBlock.FILE} or in memory/rules.md.")
    for rel in loose:
        if noManifest:  # copied to trash/ above, so removing it below loses nothing
            files[rel] = None
            print(f"warning: {rel} was not shipped by deploy (old file or your own); moved to trash/")
        else:
            print(f"note: {rel} was not shipped by deploy; left as it is (own skills: a name without `{SKILL_PREFIX}`)")
    for name, content in files.items():
        dst = target / name
        if content is None:
            dst.unlink()
        elif not dst.is_file() or dst.read_bytes() != content:
            fsUtil.atomicWrite(dst, content, root=target)
    for note in ensureMerged(target):
        print(note)
    obsidian.apply(target)
    for rel, content in skeleton(target).items():
        if content is None:
            (target / rel).unlink()
        else:
            fsUtil.atomicWrite(target / rel, content, root=target)
    tidy(target)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    # the manifest before version.txt: a crash between them leaves "not up to date"
    manifest.write(target, new, {n: c for n, c in files.items() if c is not None}, fmt, templateHashes(target))
    fsUtil.atomicWrite(target / RUNTIME_DIR / update.VERSION_FILE,
                       f"version: {new}\ndeployed: {stamp}\ncommit: {gitCommit()}\n", root=target)
    print(f"{len(plan)} files changed; deployed {new} to {target}")
    restartPrograms(target)
    return kept


def tidy(target: Path) -> None:
    """Caches of removed modules, empty folders of removed files; the launcher can be run (a release archive lost that)."""
    launcher = target / RUNTIME_DIR / "brain"
    if os.name == "posix" and launcher.is_file():
        launcher.chmod(launcher.stat().st_mode | 0o111)
    for cache in sorted((target / RUNTIME_DIR).rglob("__pycache__")):
        if not any(cache.parent.glob("*.py")):
            shutil.rmtree(cache, ignore_errors=True)
    for rel in [*SKILLS_TARGETS, Path(RUNTIME_DIR)]:
        for d in sorted((target / rel).rglob("*"), reverse=True):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()


def restartPrograms(target: Path) -> None:
    """The capture listener and the sync service of this brain run the old code until they are restarted."""
    from capture import hotkey  # noqa: PLC0415
    from sync import service as syncService  # noqa: PLC0415
    for note in (hotkey.restartIfRunning(target), syncService.restart(target)):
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
    templated = set(skeleton(folder))  # template files deploy may add or refresh
    kept = deploy(folder, makeBackup=False)
    problems = []
    system = set(wanted(folder)) | set(kept) | {f"{RUNTIME_DIR}/{update.VERSION_FILE}", TRIAL_MARK, *MERGED,
                                       *(f"{obsidian.FOLDER}/{n}" for n in obsidian.SETTINGS), *templated}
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
                         input="{}", capture_output=True, text=True, encoding="utf-8", env=env)
    if ctx.returncode != 0 or "# brain context" not in ctx.stdout:
        problems.append(f"hooks/sessionStart.py failed: {ctx.stderr.strip()[-300:]}")
    for hook in ("stop.py", "preToolUse.py", "userPrompt.py"):  # their own import chains; must exit 0 with empty input
        r = subprocess.run([sys.executable, "-I", str(folder / RUNTIME_DIR / "hooks" / hook)], cwd=folder, input="{}",
                           capture_output=True, text=True, encoding="utf-8", env=env)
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
