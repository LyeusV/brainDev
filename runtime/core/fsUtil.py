"""Safe file writes for the brain: one place for atomic writes, BOM-tolerant reads and the write boundary.

  atomicWrite(path, text|bytes, root=None, keepNewlines=False, expect=ANY)
                                  temp file in the same folder + os.replace; with root: refuse paths outside
                                  root (also through a symlink/junction) and bad names. A symlinked file is
                                  always refused (os.replace would replace the link, not its target).
                                  keepNewlines: for files the user owns (project settings): keep their CRLF and BOM
                                  expect: what the file held when it was read (text or bytes; None: no file);
                                  another content by now, by a parallel edit: Changed, nothing written
  rewrite(path, change, root)     change(text) -> text of a note, never over a version that came in between
  copyFile(src, dst, root=None)   the same for a file copy
  readText(path)                  utf-8, a BOM (PowerShell 5.1 writes one) is dropped
  readNote(path)                  a note's text whatever program wrote it (UTF-8, UTF-16, Turkish Windows code page): for
                                  showing only, never to write back
  isPrivate(rel)                  a file in some private/ folder (any case: Windows opens Private/ as private/)
  badName(name)                   why a file name is not portable to Windows, or None
  staleTemps(root)                temp files of a write that was killed (TEMP_PREFIX, older than TEMP_MAX_AGE)
  sideBySide(work, items)         work(item) for each, many at once when there are many: file work mostly waits
  walkFiles(root, skip)           files under root; folders named in skip, symlinks and junctions are not entered
Brain notes are written as given: LF stays LF.
"""

import codecs
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$", *(f"COM{i}" for i in [*range(1, 10), *"¹²³"]),
            *(f"LPT{i}" for i in [*range(1, 10), *"¹²³"])}
BAD_CHARS = re.compile(r'[<>:"|?*\\\x00-\x1f]')
RETRIES = 12       # Windows: a file open in another program (sync client, antivirus, editor) refuses os.replace
RETRY_WAIT = 0.015  # seconds, twice as long each time, at most 0.1 (about 1 s in all)
TEMP_PREFIX, TEMP_SUFFIX = ".bt", ".tmp"  # short: a long note name must not push the temp path over MAX_PATH
TEMP_MAX_AGE = 3600  # seconds; an older temp file is left over from a killed write
UMASK = None  # POSIX: the modes a new file does not get (read once, here: changing it later is not thread-safe)
if os.name == "posix":
    UMASK = os.umask(0o077)
    os.umask(UMASK)
BOM = b"\xef\xbb\xbf"


ANY = object()  # atomicWrite: whatever the file holds now
SIDE_BY_SIDE = 8


class WriteRefused(ValueError):
    """The path is outside the brain, its name is not allowed, or it is a link."""


class Changed(OSError):
    """Another program (sync, an agent, an editor) wrote the file after it was read: read it again."""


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
        parts = path.relative_to(root).parts
    except ValueError:  # root spelled differently (short name, link): folders from the resolved paths, name as given
        real = Path(os.path.realpath(path)).relative_to(os.path.realpath(root)).parts
        parts = (*real[:-1], path.name)
    for part in parts:
        if reason := badName(part):
            raise WriteRefused(f"bad file name {part!r}: {reason}")


def readText(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8-sig")


def _turkish(e: UnicodeError):
    return e.object[e.start:e.end].decode("cp1254", errors="replace"), e.end


codecs.register_error("brainTurkish", _turkish)


def decode(raw: bytes) -> str:
    """UTF-8; bytes that are not (a program that writes the Turkish code page, one stray byte) are read as cp1254."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="brainTurkish")


def readNote(path: Path) -> str:
    return decode(Path(path).read_bytes()).replace("\r\n", "\n")


def isPrivate(rel: str) -> bool:
    return "private" in rel.replace("\\", "/").lower().split("/")[:-1]


def inWords(rel: str) -> str:
    """rel in a message an agent may read."""
    return "a file in private/" if isPrivate(rel) else rel


# in "double" quotes; in 'single' ones and `these`, where a quote before a letter is part of the name (Ahmet'in notu.md), and
# one before a space when a file's ending comes after it (parents' notes.md); in none (git's "process path" has the name last)
PRIVATE_NAME = re.compile(r"""(?<=process[ ]path[ ])(?:[^\n]*[/\\])?private[/\\][^\n]+|
    \"(?:[^"\n]*[/\\])?private[/\\]+[^"\n]+\"|
    (['`])(?:(?:[^'"`\n]|['`](?=\w)){0,400}[/\\])?private[/\\]+(?:(?:[^'"`\n]|['`](?=\w)|(?<=\w)['`](?=[ ]\w)){1,300}?\.\w{1,8}\1(?!\w)|(?:[^'"`\n]|['`](?=\w))+\1)|
    (?<![^\s'"`(])(?:[^\s'"`(]*[/\\])?private[/\\]+(?:[^\s'"`.:,;)]|\.\w)(?:[^'"`\n]|['`](?=\w))*?
    (?=$|[\n"]|['`](?!\w)|:\s|,\s|\s(?:is|has|in)\s|\s\()""", re.I | re.X)


def hidePrivate(text: str) -> str:
    """A message of git or the system without the names of files in private/."""
    return PRIVATE_NAME.sub("a file in private/", text)


def masked(value):
    """inWords for every text in a dict or list."""
    if isinstance(value, dict):
        return {k: masked(v) for k, v in value.items()}
    return [masked(v) for v in value] if isinstance(value, list) else inWords(value) if isinstance(value, str) else value


def readOnly(path: Path) -> bool:
    try:
        st = os.stat(path)
    except OSError:
        return False
    return bool(getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_READONLY", 0)) \
        or not st.st_mode & stat.S_IWRITE


def currentBytes(path: Path) -> bytes | None:
    """The file as it is now, None when there is none. Windows refuses for a moment while another program replaces it."""
    for attempt in range(RETRIES):
        try:
            return Path(path).read_bytes()
        except FileNotFoundError:
            return None
        except PermissionError:
            if attempt == RETRIES - 1 or not os.path.isfile(path):
                raise
            time.sleep(RETRY_WAIT)


def holds(path: Path, expect: str | bytes | None) -> bool:
    """The file has this content: bytes, or a text as readText gives it (None: there is no file)."""
    raw = currentBytes(path)
    if raw is None or expect is None or isinstance(expect, bytes):
        return raw == expect
    try:
        return raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n") == expect
    except UnicodeDecodeError:
        return False


def replace(src: Path, dst: Path, expect=ANY) -> None:
    """os.replace with a short retry loop for files locked on Windows (not for read-only files). expect: see
    atomicWrite; looked at right before each try: who held the file may have written it."""
    for attempt in range(RETRIES):
        if expect is not ANY and not holds(dst, expect):
            raise Changed(f"changed meanwhile: {dst}")
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == RETRIES - 1 or readOnly(dst):
                raise
            time.sleep(min(RETRY_WAIT * 2 ** attempt, 0.1))


def modeFor(path: Path) -> int:
    """A replaced file keeps its mode, a new one gets the usual (mkstemp gives 0600: other programs could not read it)."""
    try:
        return stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        return 0o666 & ~UMASK


def _atomic(path: Path, fill, root: Path | None, expect=ANY) -> None:
    path = Path(path)
    if root is not None:
        check(path, root)
    if path.is_symlink() or getattr(os.path, "isjunction", lambda p: False)(path):
        raise WriteRefused(f"is a link; write its target instead: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=TEMP_PREFIX, suffix=TEMP_SUFFIX, dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            fill(f)
            f.flush()
            os.fsync(f.fileno())
        if UMASK is not None:
            os.chmod(tmp, modeFor(path))
        replace(Path(tmp), path, expect)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def sameStyle(path: Path, raw: bytes) -> bytes:
    """raw (LF) in the newline style and BOM of the existing file at path."""
    try:
        old = Path(path).read_bytes()
    except OSError:
        return raw
    if b"\r\n" in old:
        raw = raw.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    if old.startswith(BOM) and not raw.startswith(BOM):
        raw = BOM + raw
    return raw


def atomicWrite(path: Path, data: str | bytes, root: Path | None = None, encoding: str = "utf-8",
                keepNewlines: bool = False, expect=ANY) -> None:
    """Write the whole file or nothing. root: the brain; writes outside it are refused.
    keepNewlines: keep the existing file's CRLF and BOM (files the user owns).
    expect: what data was made from (bytes, or readText's text; None: no file): if it is another by now, Changed."""
    raw = data.encode(encoding) if isinstance(data, str) else data
    if keepNewlines:
        raw = sameStyle(path, raw)
    _atomic(path, lambda f: f.write(raw), root, expect)


def rewrite(path: Path, change, root: Path, start: str | None = None, before=lambda: None) -> str:
    """change(text) -> text of a note (LF, whatever the file has: its CRLF and BOM stay), written back; the new text.
    Our locks do not hold sync, agents and editors: when one of them wrote the note since it was read, it is read
    again and changed again, never overwritten. start: the text of a note that is not there yet (None: it must be);
    before: called before the write (the undo journal)."""
    for _ in range(20):
        raw = currentBytes(path)
        if raw is None and start is None:
            raise FileNotFoundError(path)
        old = start if raw is None else decode(raw).replace("\r\n", "\n")
        new = change(old)
        if raw is not None and new == old:
            return new
        before()
        try:
            atomicWrite(path, new, root, keepNewlines=True, expect=raw)
            return new
        except Changed:
            continue
    raise Changed(str(path))


def copyFile(src: Path, dst: Path, root: Path | None = None) -> None:
    """Copy src to dst atomically (content and modified time)."""
    with open(src, "rb") as s:
        _atomic(dst, lambda f: shutil.copyfileobj(s, f), root)
    shutil.copystat(src, dst)


def isTemp(path: Path) -> bool:
    return path.name.startswith(TEMP_PREFIX) and path.name.endswith(TEMP_SUFFIX)


def staleTemps(root: Path, now: float | None = None) -> list[Path]:
    """Temp files left by a killed write (hook timeout, power loss) anywhere under root."""
    now = now or time.time()
    out = []
    for p in walkFiles(root, {".git"}):
        if not isTemp(p):
            continue
        try:
            if now - p.stat().st_mtime > TEMP_MAX_AGE:
                out.append(p)
        except OSError:
            continue
    return out



def sideBySide(work, items: list):
    """work(item) for each item: an iterator over the results in order (read it, or nothing runs). Only many items are
    worth threads: opening or writing a file waits for the disk and the virus scanner, milliseconds each."""
    if len(items) < 2 * SIDE_BY_SIDE:
        yield from map(work, items)
        return
    from concurrent.futures import ThreadPoolExecutor  # noqa: PLC0415  (hooks seldom need it: 10 ms to import)
    with ThreadPoolExecutor(SIDE_BY_SIDE) as pool:
        for i in range(0, len(items), 500):  # not all results in memory at once
            yield from pool.map(work, items[i:i + 500])


def longPath(path: Path) -> str:
    """For copying and deleting whole trees: Windows refuses paths over 260 letters unless they are written like this."""
    full = os.path.abspath(path)
    if sys.platform != "win32" or full.startswith("\\\\?\\"):
        return full
    return "\\\\?\\UNC" + full[1:] if full.startswith("\\\\") else "\\\\?\\" + full


def writableRetry(func, path, _exc) -> None:
    """rmtree helper: git writes its object files read-only and Windows refuses to delete those; clear it, retry."""
    os.chmod(path, stat.S_IWRITE)
    func(path)


def unlink(path: Path) -> None:
    """Delete one file, a read-only one too (Windows refuses it at first)."""
    try:
        os.unlink(longPath(path))
    except PermissionError:
        writableRetry(os.unlink, longPath(path), None)


# extra arguments for shutil rmtree: it then also removes read-only files (a copied or backed-up .git/)
RMTREE_READONLY = {"onexc": writableRetry} if sys.version_info >= (3, 12) else {"onerror": writableRetry}


def isLink(path: Path) -> bool:
    """A symlink or a Windows junction (a junction is not a symlink for os.path.islink)."""
    return os.path.islink(path) or bool(getattr(os.path, "isjunction", lambda p: False)(path))


def walkFiles(root: Path, skip: set | frozenset = frozenset()):
    """Files under root, sorted per folder. Folders named in skip (at any depth), symlinked or junction folders
    and symlinked files are skipped: a link inside the brain must not loop or reach files outside it."""
    for top, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in skip and not isLink(os.path.join(top, d)))
        for name in sorted(files):
            path = Path(top) / name
            if not os.path.islink(path):
                yield path


def removeTemp(path: Path) -> None:
    """Remove one of our own leftover temp files (never a note: only TEMP_PREFIX*TEMP_SUFFIX names)."""
    path = Path(path)
    if isTemp(path):
        path.unlink(missing_ok=True)


def wellFormed(data):
    """The JSON of a page with half characters (an emoji cut in two) replaced: they fit in no file."""
    if isinstance(data, str):
        return data if data.isascii() else data.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace")
    if isinstance(data, list):
        return [wellFormed(x) for x in data]
    return {wellFormed(k): wellFormed(v) for k, v in data.items()} if isinstance(data, dict) else data
