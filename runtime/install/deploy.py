"""brain deploy: install or update a brain's system files from brainDev (run from brainDev only).

Deploy owns: MANAGED_FILES, the generated Codex/Antigravity hook files, brain-* skills and the whole
runtime folder (<brain>/.brain/, a copy of brainDev/runtime/ without __pycache__). Files it owned before
and the source no longer has are removed. Notes and memory are never touched.
.brain/manifest.json records the data format and the sha256 of every owned file; an owned file changed in the
brain since the last deploy is copied to trash/ first (install/manifest.py). The user block of AGENTS.md
(between its user rules markers) is the user's: deploy keeps it exactly (install/userBlock.py).
An older data format is not migrated here: deploy prints the plan and asks for `brain migrate` (install/migrate.py).
"""

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from clients import agents
from core import fsUtil, paths
from doctor import doctor
from install import manifest, migrate, obsidian, update, userBlock

DEV_ROOT = paths.ROOT
TEMPLATE = DEV_ROOT / "template"
SOURCE = paths.RUNTIME  # brainDev/runtime/, copied to <brain>/.brain/
ADAPTERS = DEV_ROOT / "adapters"
SKILLS = DEV_ROOT / "skills"
SKILLS_TARGETS = [Path(".claude") / "skills", Path(".agents") / "skills"]  # Claude; Codex + Antigravity
SKILL_PREFIX = "brain-"  # deploy owns only these skill folders; other skills are the user's
RUNTIME_DIR = paths.RUNTIME_DIR
SHIPPED_SUFFIXES = {".py", ".cmd"}  # nothing else under runtime/ is copied (editor backups, .env ...)
TRIAL_MARK = ".brainTrial"  # marks a trial copy, so a re-run may replace it
IGNORE_FILE = ".ignore"  # ripgrep (agent search) skips these; user lines are kept
IGNORE_LINES = ["private/", "trash/", "inbox/.raw/", ".bt*.tmp"]  # .bt*.tmp: temp file of an interrupted write (fsUtil)
# Files deploy owns in the brain (brain path: source). Do not edit them in the brain (AGENTS.md: only its
# user block); personal Claude settings go to .claude/settings.local.json.
SEEDS = ["memory/*.md", "knowledge/index.md"]  # added when missing (older brains), never replaced
MANAGED_FILES = {
    "AGENTS.md": TEMPLATE / "AGENTS.md",
    "CLAUDE.md": TEMPLATE / "CLAUDE.md",
    ".claude/settings.json": ADAPTERS / "claude" / "settings.json",
}


def gitCommit() -> str:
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
    owned = [f"{rel.as_posix()}/{SKILL_PREFIX}*" for rel in SKILLS_TARGETS] + [RUNTIME_DIR]
    for pattern in owned:  # current deployed files; removed unless the source still has them
        for old in target.glob(pattern):
            for f in ([old] if old.is_file() else old.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    files[f.relative_to(target).as_posix()] = None
    for skill in (s for s in SKILLS.iterdir() if s.is_dir() and s.name.startswith(SKILL_PREFIX)):
        for f in (f for f in skill.rglob("*") if f.is_file()):
            for rel in SKILLS_TARGETS:
                files[f"{rel.as_posix()}/{skill.name}/{f.relative_to(skill).as_posix()}"] = f.read_bytes()
    for f in SOURCE.rglob("*"):  # the whole runtime tree, subfolders included
        if f.is_file() and f.suffix in SHIPPED_SUFFIXES and "__pycache__" not in f.relative_to(SOURCE).parts:
            files[f"{RUNTIME_DIR}/{f.relative_to(SOURCE).as_posix()}"] = f.read_bytes()
    files.pop(f"{RUNTIME_DIR}/{update.VERSION_FILE}", None)  # always rewritten, compared by version
    files.pop(f"{RUNTIME_DIR}/{manifest.FILE}", None)  # always rewritten, describes the others
    return files


def shipped(rel: str) -> set[bytes]:
    """Every version of template/<rel> in git history (line endings ignored)."""
    try:
        log = subprocess.run(["git", "-C", str(DEV_ROOT), "log", "--format=%H", "--", f"template/{rel}"],
                             capture_output=True, text=True, check=True).stdout.split()
        return {subprocess.run(["git", "-C", str(DEV_ROOT), "show", f"{h}:template/{rel}"],
                               capture_output=True, check=True).stdout.replace(b"\r\n", b"\n") for h in log}
    except (OSError, subprocess.CalledProcessError):
        return set()


def skeleton(target: Path) -> dict[str, bytes]:
    """Template files to write: missing folders (.gitkeep), missing seed files (SEEDS) and note templates
    that are missing or still exactly an earlier shipped version (a file the user changed is never touched)."""
    out = {}
    for f in TEMPLATE.rglob(".gitkeep"):
        rel = f.relative_to(TEMPLATE)
        if not (target / rel.parent).is_dir():
            out[rel.as_posix()] = b""
    for pattern in SEEDS:
        for f in TEMPLATE.glob(pattern):
            rel = f.relative_to(TEMPLATE).as_posix()
            if not (target / rel).exists():
                out[rel] = f.read_bytes()
    for f in (TEMPLATE / "templates").glob("*.md"):
        rel, new = f"templates/{f.name}", f.read_bytes()
        dst = target / rel
        if not dst.is_file():
            out[rel] = new
        else:
            have = dst.read_bytes().replace(b"\r\n", b"\n")
            if have != new.replace(b"\r\n", b"\n") and have in shipped(rel):
                out[rel] = new
    return out


def missingIgnore(target: Path) -> list[str]:
    f = target / IGNORE_FILE
    have = fsUtil.readText(f).split() if f.is_file() else []
    return [line for line in IGNORE_LINES if line not in have]


def ensureIgnore(target: Path) -> None:
    if not (missing := missingIgnore(target)):
        return
    f = target / IGNORE_FILE
    text = fsUtil.readText(f) if f.is_file() else ""
    fsUtil.atomicWrite(f, text + ("\n" if text and not text.endswith("\n") else "") + "\n".join(missing) + "\n", root=target)


def brokenBlock(target: Path) -> bool:
    f = target / userBlock.FILE
    return f.is_file() and userBlock.broken(f.read_bytes())


def toKeep(target: Path, files: dict[str, bytes | None]) -> list[str]:
    """Owned files to copy to trash/ before deploy writes: changed in the brain, or AGENTS.md with broken markers."""
    rels = manifest.localChanges(target, files)
    return rels + [userBlock.FILE] if brokenBlock(target) and userBlock.FILE not in rels else rels


def changes(target: Path) -> list[str]:
    """Deploy plan: lines like 'update AGENTS.md', 'add ...', 'remove ...'."""
    out = [f"update {IGNORE_FILE} (+ {' '.join(m)})"] if (m := missingIgnore(target)) else []
    out += [f"update {obsidian.FOLDER}/{name} (brain keys only)" for name in obsidian.pending(target)]
    out += [f"{'update' if (target / rel).exists() else 'add'} {rel}" for rel in skeleton(target)]
    files = wanted(target)
    out += [f"keep {rel} (changed in the brain; a copy goes to trash/)" for rel in manifest.localChanges(target, files)]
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
    """Returns the trash/ copies of owned files that were changed in the brain."""
    if not paths.isBrain(target):
        sys.exit(f"error: {target} is not a brain (needs AGENTS.md and memory/). Use init first.")
    have, new = update.installed(target).get("version", "none"), sourceVersion()
    plan = changes(target)
    print(f"version: {have} -> {new}")
    fmt = manifest.brainFormat(target)
    if fmt > manifest.FORMAT:
        print(f"warning: brain data format {fmt} is newer than this brainDev knows ({manifest.FORMAT}); update brainDev first")
    if check:
        print("\n".join(plan) if plan else "no file changes")
        pendingMigration(target)
        return []
    if not plan and have == new and manifest.path(target).is_file():
        print("already up to date")
        pendingMigration(target)
        return []
    if makeBackup:
        print(f"backup: {update.backup(target)}")
    files = wanted(target)
    broken = brokenBlock(target)
    kept = manifest.keep(target, toKeep(target, files))
    for copy in kept:
        rel = copy.split('/', 2)[2]
        if rel == userBlock.FILE and broken:
            print(f"warning: {rel}: the user rules markers were broken (missing, doubled or out of order); "
                  f"your version is in {copy}. Copy your rules back between the markers.")
        else:
            print(f"warning: {rel} was changed in the brain; your version is in {copy}. "
                  f"Personal rules belong in the user rules block of {userBlock.FILE} or in memory/rules.md.")
    for name, content in files.items():
        dst = target / name
        if content is None:
            dst.unlink()
        elif not dst.is_file() or dst.read_bytes() != content:
            fsUtil.atomicWrite(dst, content, root=target)
    ensureIgnore(target)
    obsidian.apply(target)
    for rel, content in skeleton(target).items():
        fsUtil.atomicWrite(target / rel, content, root=target)
    for cache in sorted((target / RUNTIME_DIR).rglob("__pycache__")):  # caches of removed modules
        if not any(cache.parent.glob("*.py")):
            shutil.rmtree(cache, ignore_errors=True)
    for rel in [*SKILLS_TARGETS, Path(RUNTIME_DIR)]:  # drop empty folders of removed files
        for d in sorted((target / rel).rglob("*"), reverse=True):
            if d.is_dir() and not any(d.iterdir()):
                d.rmdir()
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    fsUtil.atomicWrite(target / RUNTIME_DIR / update.VERSION_FILE,
                       f"version: {new}\ndeployed: {stamp}\ncommit: {gitCommit()}\nsource: {DEV_ROOT}\n", root=target)
    manifest.write(target, new, {n: c for n, c in files.items() if c is not None}, fmt)
    print(f"{len(plan)} files changed; deployed {new} to {target}")
    pendingMigration(target)
    return kept


def pendingMigration(target: Path) -> None:
    """Deploy never migrates notes itself: it shows the plan and the command (the user runs brain migrate)."""
    if text := migrate.notice(target):
        print(text)


def trial(target: Path, folder: Path | None, keep: bool) -> None:
    """Deploy into a copy of the brain and check it; the real brain is not touched."""
    if not paths.isBrain(target):
        sys.exit(f"error: {target} is not a brain.")
    folder = (folder or target.parent / "testBrain").resolve()
    if folder == target or target in folder.parents or DEV_ROOT == folder or DEV_ROOT in folder.parents:
        sys.exit("error: trial folder must be outside the brain and brainDev.")
    if folder.exists():
        if not (folder / TRIAL_MARK).is_file():
            sys.exit(f"error: {folder} exists and is not a trial copy; give another folder.")
        shutil.rmtree(folder)
    shutil.copytree(target, folder, ignore=shutil.ignore_patterns("__pycache__"))
    fsUtil.atomicWrite(folder / TRIAL_MARK, f"trial copy of {target}\n", root=folder)
    print(f"trial copy: {folder}")
    templated = set(skeleton(folder))  # template files deploy may add or refresh
    kept = deploy(folder, makeBackup=False)
    problems = []
    system = set(wanted(folder)) | set(kept) | {f"{RUNTIME_DIR}/{update.VERSION_FILE}", TRIAL_MARK, IGNORE_FILE,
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
    env = {**os.environ, "BRAIN_HOOK_RAISE": "1"}  # hooks hide crashes from the agent, not from the trial
    env.pop("BRAIN_SKIP", None)
    ctx = subprocess.run([sys.executable, "-I", str(folder / RUNTIME_DIR / "hooks" / "sessionStart.py")], cwd=folder,
                         input="{}", capture_output=True, text=True, encoding="utf-8", env=env)
    if ctx.returncode != 0 or "# brain context" not in ctx.stdout:
        problems.append(f"hooks/sessionStart.py failed: {ctx.stderr.strip()[-300:]}")
    for hook in ("stop.py", "preToolUse.py"):  # their own import chains; must exit 0 with empty input
        r = subprocess.run([sys.executable, "-I", str(folder / RUNTIME_DIR / "hooks" / hook)], cwd=folder, input="{}",
                           capture_output=True, text=True, encoding="utf-8", env=env)
        if r.returncode != 0:
            problems.append(f"hooks/{hook} failed (exit {r.returncode}): {r.stderr.strip()[-300:]}")
    problems += [f"doctor: {msg}" for level, msg in doctor.check(folder) if level == "error"]
    print("\n".join(problems) if problems else "trial ok: notes unchanged, version, context and doctor work")
    if keep:
        print(f"kept {folder}: open it in your agent to test; delete the folder when done.")
    else:
        shutil.rmtree(folder)
        print("trial copy deleted")
    if problems:
        sys.exit(1)
