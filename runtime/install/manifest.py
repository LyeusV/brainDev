"""<brain>/.brain/manifest.json: the brain's data format and every file deploy owns, with its sha256.

  {"format": 1, "version": "0.3.1", "files": {"AGENTS.md": "<sha256>", ...}}

format is the version of the brain's data (docs/brainFormat.md); only a migration changes it. A brain without
a manifest gets it from its layout (0: old daily/ layout, 1: plans/ + diary/). A managed file whose hash differs
from the manifest was changed in the brain: deploy copies it to trash/ before it replaces or removes it.
"""

import hashlib
import json
from datetime import datetime
from pathlib import Path

from core import fsUtil, paths

FORMAT = 1  # the newest data format this runtime knows (docs/brainFormat.md)
FILE = "manifest.json"  # in <brain>/.brain/


def path(brain: Path) -> Path:
    return brain / paths.RUNTIME_DIR / FILE


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read(brain: Path) -> dict:
    """The manifest, {} if missing or unreadable."""
    try:
        data = json.loads(fsUtil.readText(path(brain)))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def layoutFormat(brain: Path) -> int:
    """Format guessed from the folders: 1 with plans/ and diary/ and no daily/, else 0."""
    new = (brain / "plans").is_dir() and (brain / "diary").is_dir() and not (brain / "daily").is_dir()
    return 1 if new else 0


def brainFormat(brain: Path) -> int:
    value = read(brain).get("format")
    return value if isinstance(value, int) and not isinstance(value, bool) else layoutFormat(brain)


def localChanges(brain: Path, files: dict[str, bytes | None]) -> list[str]:
    """Managed files deploy will replace or remove that were changed in the brain since the last deploy."""
    known = read(brain).get("files")
    if not isinstance(known, dict):
        return []
    out = []
    for rel, new in sorted(files.items()):
        old, dst = known.get(rel), brain / rel
        if isinstance(old, str) and dst.is_file():
            have = dst.read_bytes()
            if have != new and sha(have) != old:
                out.append(rel)
    return out


def keep(brain: Path, rels: list[str]) -> list[str]:
    """Copy these files to trash/<YYYY-MM-DD-HHmm>/<rel> (K17: the user's change is never lost). Returns the copies."""
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    name, n = stamp, 2
    while rels and (brain / "trash" / name).exists():
        name, n = f"{stamp}-{n}", n + 1
    out = []
    for rel in rels:
        dst = brain / "trash" / name / rel
        fsUtil.atomicWrite(dst, (brain / rel).read_bytes(), root=brain)
        out.append(dst.relative_to(brain).as_posix())
    return out


def write(brain: Path, version: str, files: dict[str, bytes], fmt: int) -> None:
    data = {"format": fmt, "version": version, "files": {rel: sha(c) for rel, c in sorted(files.items())}}
    fsUtil.atomicWrite(path(brain), json.dumps(data, indent=2) + "\n", root=brain)
