"""Shared by the random tests: throwaway brains, two machines over a bare repository, random notes."""

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from tests import helpers

os.environ.pop("CLAUDE_CODE_SESSION_ID", None)  # else brain takes what happens here for that session's work
GIT_CONFIG = Path(helpers.DATA.name) / "gitconfig"
GIT_CONFIG.write_text("[user]\n name = tester\n email = tester@example.invalid\n[init]\n defaultBranch = main\n", encoding="utf-8")
os.environ.update(GIT_CONFIG_GLOBAL=str(GIT_CONFIG), GIT_CONFIG_NOSYSTEM="1")

from core import fsUtil  # noqa: E402
from sync import sync  # noqa: E402

WORDS = "süt ekmek plan rapor fatura toplantı servis motor kablo pin ders ödev kitap yol ev araba boya vida lehim ışık".split()


class Folder:
    """A temporary folder; with it as path: its path, removed at the end (also long paths and read-only files)."""

    def __enter__(self) -> Path:
        self.path = Path(tempfile.mkdtemp(prefix="brainFuzz")).resolve()
        return self.path

    def __exit__(self, *_):
        shutil.rmtree(fsUtil.longPath(self.path), **fsUtil.RMTREE_READONLY)


def write(brain: Path, rel: str, text: str) -> None:
    path = brain / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))


def files(brain: Path, skip: tuple = (".git",)) -> dict[str, bytes]:
    """Every file: path relative to the brain -> content."""
    return {p.relative_to(brain).as_posix(): p.read_bytes() for p in brain.rglob("*")
            if p.is_file() and p.relative_to(brain).parts[0] not in skip}


def two(root: Path, notes: dict[str, str]) -> tuple[Path, Path]:
    """The brains "pc" and "server" with the same notes, synced over a bare repository."""
    remote, a, b = root / "remote.git", root / "pc", root / "server"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True, stdin=subprocess.DEVNULL)
    for rel, text in {"AGENTS.md": "# brain\n", "memory/profile.md": "# Profile\n", **notes}.items():
        write(a, rel, text)
    sync.init(a, str(remote))
    subprocess.run(["git", "clone", "-q", str(remote), str(b)], check=True, stdin=subprocess.DEVNULL)
    sync.turnOn(b)
    for brain in (a, b):
        cfg = sync.config(brain)
        cfg["machine"] = brain.name
        sync.saveConfig(brain, cfg)
    return a, b
