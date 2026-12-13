"""Safe file writes for the brain: one place for atomic writes, BOM-tolerant reads and the write boundary.

  atomicWrite(path, text|bytes, root=None)   temp file in the same folder + os.replace; with root: refuse
                                             paths outside root (also through a symlink/junction) and bad names
  copyFile(src, dst, root=None)              the same for a file copy
  readText(path)                             utf-8, a BOM (PowerShell 5.1 writes one) is dropped
  badName(name)                              why a file name is not portable to Windows, or None
Text is written as given (no newline translation): LF stays LF.
"""

import os
import re
import shutil
import tempfile
import time
from pathlib import Path

RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
BAD_CHARS = re.compile(r'[<>:"|?*\x00-\x1f]')
RETRIES = 5        # Windows: a file open in another program (sync client, antivirus, editor) refuses os.replace
RETRY_WAIT = 0.225  # seconds


class WriteRefused(ValueError):
    """The path is outside the brain or its name is not allowed."""


def badName(name: str) -> str | None:
    """Reason the file or folder name is not allowed, or None."""
    if not name or name in (".", ".."):
        return "empty or dot name"
    if BAD_CHARS.search(name):
        return "has one of <>:\"|?* or a control character"
    if name[-1] in ". ":
        return "ends with a dot or space"
    if name.split(".")[0].rstrip(" ").upper() in RESERVED:
        return "reserved Windows name"
    return None


def inside(path: Path, root: Path) -> bool:
    """True if path, with every symlink and junction resolved, is root or below it."""
    real, base = Path(os.path.realpath(path)), Path(os.path.realpath(root))
    return real == base or base in real.parents


def check(path: Path, root: Path) -> None:
    """Raise WriteRefused unless path is a writable place inside root."""
    path = Path(path)
    if not path.is_absolute():
        raise WriteRefused(f"not an absolute path: {path}")
    if not inside(path, root):
        raise WriteRefused(f"outside the brain (or through a link leading out): {path}")
    try:  # names as given: Windows would silently drop a trailing dot or space
        rel = path.relative_to(root)
    except ValueError:  # root spelled differently (short name, link); the resolved path is checked above
        rel = Path(path.name)
    for part in rel.parts:
        if reason := badName(part):
            raise WriteRefused(f"bad file name {part!r}: {reason}")


def readText(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def replace(src: Path, dst: Path) -> None:
    """os.replace with a short retry loop for files locked on Windows."""
    for attempt in range(RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == RETRIES - 1:
                raise
            time.sleep(RETRY_WAIT)


def _atomic(path: Path, fill, root: Path | None) -> None:
    path = Path(path)
    if root is not None:
        check(path, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            fill(f)
            f.flush()
            os.fsync(f.fileno())
        replace(Path(tmp), path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def atomicWrite(path: Path, data: str | bytes, root: Path | None = None, encoding: str = "utf-8") -> None:
    """Write the whole file or nothing. root: the brain; writes outside it are refused."""
    raw = data.encode(encoding) if isinstance(data, str) else data
    _atomic(path, lambda f: f.write(raw), root)


def copyFile(src: Path, dst: Path, root: Path | None = None) -> None:
    """Copy src to dst atomically (content and modified time)."""
    with open(src, "rb") as s:
        _atomic(dst, lambda f: shutil.copyfileobj(s, f), root)
    shutil.copystat(src, dst)
