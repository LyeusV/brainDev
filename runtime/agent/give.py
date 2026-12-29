"""A file of this computer in the chat: the agent calls the tool giveFile (bridge.py, an MCP server of the turn), here it is looked at and
copied, connector.give brings the copy to the server. Only from the folders agents may work in, never from the private folder or the trash
of a brain."""

import contextlib
import hashlib
import os
import sys
import threading
import unicodedata
from pathlib import Path

from agent import folders, journal
from core import fsUtil, paths

FILE_MAX = 20 * 1024 * 1024
A_TURN = 20  # files of one turn
SERVER, TOOL = "brainChat", "giveFile"  # a name of its own: the user may have an MCP server "brain"


class No(Exception):
    """The agent hears why."""


def python() -> str:
    """python, not pythonw: its input and output are pipes."""
    exe = Path(sys.executable)
    return str(exe.with_name("python.exe")) if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists() else str(exe)


def bridge(box: Path, what: str) -> list[str]:
    return [python(), "-I", str(Path(__file__).with_name("bridge.py")), what, str(box), str(os.getpid())]


def shown(name: str) -> str:
    """Its name for the page and for saving: nothing in it that is not seen or turns the text around."""
    clean = "".join("_" if c in '<>:"/\\|?*' or unicodedata.category(c)[0] == "C" else c for c in name).strip(" .")
    stem, dot, end = clean.rpartition(".")
    return clean if len(clean) <= 120 else f"{stem[:100]}{dot}{end[:19]}" if dot else clean[:120]


def read(brain: Path, cwd: str, path) -> tuple[str, bytes]:
    """(its name, what is in it)"""
    if not isinstance(path, str) or not path.strip() or "\0" in path:
        raise No("Give the path of one file.")
    where = Path(os.path.realpath(os.path.join(cwd, os.path.expanduser(path.strip()))))
    roots = [Path(os.path.realpath(f)) for f in dict.fromkeys([cwd, *(f["path"] for f in folders.all(brain))])]
    inside = [where.relative_to(r).as_posix() for r in roots if where.is_relative_to(r)]
    if not inside:
        raise No("Only files in these folders can be given: " + "; ".join(map(str, roots)))
    trash = any(p.name.lower() == "trash" and (paths.isBrain(p.parent) or p.parent == Path(os.path.realpath(brain))) for p in where.parents)
    if trash or all(fsUtil.isPrivate(rel) for rel in inside):
        raise No("Nothing of a private folder or the brain's trash is given.")
    try:
        if not where.is_file():
            raise No("There is no such file (a folder: make an archive of it first).")
        if where.stat().st_size > FILE_MAX:
            raise No("It is larger than 20 MB.")
        with open(where, "rb") as f:
            data = f.read(FILE_MAX + 1)
    except OSError as e:
        raise No(f"It cannot be read: {e.strerror}") from None
    if len(data) > FILE_MAX or not data:
        raise No("It is empty." if not data else "It is larger than 20 MB.")
    return shown(where.name) or "file", data


def keep(folder: Path, data: bytes) -> str:
    """The copy that waits for the server: what the file was when it was given. Its name is its hash."""
    sha = hashlib.sha256(data).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    fsUtil.atomicWrite(folder / sha, data)
    return sha


# ---- what bridge.py asks ----
def clear(box: Path) -> None:
    for f in box.glob("*.json"):
        with contextlib.suppress(OSError):
            f.unlink()


def listen(box: Path, done: threading.Event, answer) -> None:
    """answer(question) -> dict for each question of bridge.py, each in a thread of its own; None: nobody gets one any more."""
    def one(q: dict, out: Path) -> None:
        say = answer(q)
        if say is not None:
            with contextlib.suppress(OSError):
                journal.save(out, say)
    seen = set()
    while not done.is_set():
        for f in box.glob("*.ask.json"):
            if f.name not in seen and (q := journal.load(f, {})):
                seen.add(f.name)
                threading.Thread(target=one, args=(q, f.with_name(f.name.replace(".ask.", ".answer."))), daemon=True).start()
        done.wait(0.2)


@contextlib.contextmanager
def tool(job):
    """The command of the MCP server with the one tool, for an agent that needs bridge.py for nothing else."""
    box, done = job.book.dir / "asks" / job.id, threading.Event()
    box.mkdir(parents=True, exist_ok=True)
    clear(box)
    threading.Thread(target=listen, args=(box, done, lambda q: job.give(q.get("path"))), daemon=True).start()
    try:
        yield bridge(box, "give")
    finally:
        done.set()
        clear(box)

