"""Does an update leave exactly what a new install makes? (user, 2026-12-22: an update must never leave junk behind.)

  python tools/updateCheck.py [ref]   ref: the version to update from (default: the last release tag, else HEAD~1)

A brain is made from the old version with a few notes, updated to the files here, and compared with a new brain of the
files here: no file more, none less, none different, and the notes unchanged. tools/release.py --publish runs it and
refuses to publish when something differs. A difference means: this version needs a cleanup or migration step in deploy.
"""

import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARTS = ["runtime", "template", "skills", "README.md", "VERSION"]
STAMPED = {".brain/version.txt"}  # says when it was deployed
NOTES = {"notes/note-2026-01-02.md": "hello\n", "plans/plan-2026-01-02.md": "# 2026-01-02\n\n## Plan\n- [ ] a\n",
         "memory/rules.md": "- my rule\n", "private/private-2026-01-02.md": "mine\n"}


def lastRelease() -> str:
    tags = subprocess.run(["git", "-C", str(ROOT), "tag", "--list", "v*", "--sort=-v:refname"], capture_output=True, text=True).stdout.split()
    return tags[0] if tags else "HEAD~1"


def unpack(ref: str, to: Path) -> Path:
    data = subprocess.run(["git", "-C", str(ROOT), "archive", ref, *PARTS], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(to, filter="data")
    return to


def brain(source: Path, *args: str, data: Path) -> None:
    env = {**os.environ, "LOCALAPPDATA": str(data), "BRAIN_NO_SERVICE": "1", "BRAIN_NO_BACKGROUND": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    r = subprocess.run([sys.executable, str(source / "runtime" / "brain.py"), *args], env=env, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"error: brain {' '.join(args)} failed: {(r.stdout + r.stderr).strip()[-600:]}")


def files(folder: Path) -> dict[str, bytes]:
    return {rel: p.read_bytes() for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts
            and (rel := p.relative_to(folder).as_posix()) not in STAMPED}


def compare(old: Path, new: Path, tmp: Path) -> list[str]:
    """Problems (empty: fine). Both brains are made at the same path: some hook files hold it."""
    target, data, got = tmp / "brain", tmp / "data", []
    for sources in ((old, new), (new,)):
        for n, source in enumerate(sources):
            brain(source, "deploy" if n else "init", str(target), data=data)
            if not n:
                for rel, text in NOTES.items():
                    (target / rel).parent.mkdir(parents=True, exist_ok=True)
                    (target / rel).write_bytes(text.encode())
        got.append(files(target))
        shutil.rmtree(target)
    updated, fresh = got
    return [f"left behind by the update: {r}" for r in sorted(set(updated) - set(fresh))] \
        + [f"missing after the update: {r}" for r in sorted(set(fresh) - set(updated))] \
        + [f"differs from a new install: {r}" for r in sorted(set(fresh) & set(updated)) if fresh[r] != updated[r]]


def check(ref: str = "") -> list[str]:
    ref = ref or lastRelease()
    with tempfile.TemporaryDirectory() as tmp:
        old = unpack(ref, Path(tmp) / "old")
        problems = compare(old, ROOT, Path(tmp))
    print("\n".join(problems) if problems else f"update from {ref} leaves exactly a new install")
    return problems


if __name__ == "__main__":
    sys.exit(1 if check(*sys.argv[1:2]) else 0)
