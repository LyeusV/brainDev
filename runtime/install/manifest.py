"""<brain>/.brain/manifest.json: the brain's data format and every file deploy owns, with its sha256.

  {"format": 3, "version": "0.15.0", "files": {"AGENTS.md": "<sha256>", ...}}

format is the version of the brain's data (docs/design.md, brain format section); a brain without a manifest has the
current one (older formats are no longer supported). A managed file whose hash differs
from the manifest was changed in the brain: deploy copies it to trash/ before it replaces or removes it.
Hashes ignore line endings (CRLF = LF); AGENTS.md is hashed without its user block (install/userBlock.py).
"""

import hashlib
import json
from datetime import datetime
from pathlib import Path

from core import fsUtil, paths
from install import userBlock

FORMAT = 4  # 3: 0.15.0 file names, 4: 0.19.0 dates in them (core/names.py, install/renameDays.py); the newest data format this runtime knows (docs/design.md, brain format section)
FILE = "manifest.json"  # in <brain>/.brain/


def path(brain: Path) -> Path:
    return brain / paths.RUNTIME_DIR / FILE


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def digest(rel: str, data: bytes) -> str:
    """The hash kept for rel, line endings as LF (a git checkout or sync with autocrlf is no change);
    AGENTS.md: only the part deploy owns (the user block is the user's)."""
    return sha(userBlock.managed(data) if rel == userBlock.FILE else data.replace(b"\r\n", b"\n"))


def read(brain: Path) -> dict:
    """The manifest, {} if missing or unreadable."""
    try:
        data = json.loads(fsUtil.readText(path(brain)))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def brainFormat(brain: Path) -> int:
    value = read(brain).get("format")
    return value if isinstance(value, int) and not isinstance(value, bool) else FORMAT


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
            if have != new and digest(rel, have) != old:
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
    data = {"format": fmt, "version": version, "files": {rel: digest(rel, c) for rel, c in sorted(files.items())}}
    fsUtil.atomicWrite(path(brain), json.dumps(data, indent=2) + "\n", root=brain)
