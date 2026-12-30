"""Run git for the brain: never asks for anything (no prompt, no editor, no credential window), always times out."""

import functools
import os
import signal
import subprocess
from pathlib import Path

from core import fsUtil

LOCAL_TIMEOUT = 120
NET_TIMEOUT = 1800  # a big file on a slow line takes long; a dead line is noticed by SLOW after 20 s
SLOW = ("-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=20")
SLOW_PUSH = ("-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=90")  # after a big file the other side is silent while it checks it
SSH = "ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=10 -o ServerAliveCountMax=3"
ADVICE = ("hint:", "To ", "Warning: Permanently added", "Please make sure you have the correct access rights", "and the repository exists.")
UNREAD = "fatal: Could not read from remote repository."
REASON_LINES = 3
EMAIL = "brain@local"  # of every commit brain makes
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's empty tree (sha1 repositories)
# the user's own git settings must not change or stop the sync: line ends, hooks, commit signing, what git ignores or filters everywhere
FIXED = ("-c", "core.quotepath=false", "-c", "core.autocrlf=false", "-c", "core.safecrlf=false", "-c", "core.longpaths=true",
         "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "core.fsync=committed", "-c", "core.fsyncMethod=batch",
         "-c", "core.excludesFile=/dev/null", "-c", "core.attributesFile=/dev/null",
         # a video is neither read into memory whole nor compared with other files (a small server has not much)
         "-c", "core.bigFileThreshold=10m",
         # a folder with Git LFS rules in the brain (a downloaded project): the files themselves, not pointers to nowhere
         "-c", "filter.lfs.clean=", "-c", "filter.lfs.smudge=", "-c", "filter.lfs.process=", "-c", "filter.lfs.required=false")


class GitError(Exception):
    """git failed or timed out; str() is git's own short message, without names of private files (agents read it)."""

    def __init__(self, message: str):
        super().__init__(fsUtil.hidePrivate(message))


def env(author: str, extra: dict | None = None) -> dict:
    e = dict(os.environ)
    e.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_EDITOR": "true",
              "GIT_SEQUENCE_EDITOR": "true", "GIT_MERGE_AUTOEDIT": "no", "LC_ALL": "C", "LANG": "C",
              "GIT_AUTHOR_NAME": author, "GIT_COMMITTER_NAME": author,
              "GIT_AUTHOR_EMAIL": EMAIL, "GIT_COMMITTER_EMAIL": EMAIL})
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE"):  # set when git itself started us (a hook of another repo)
        e.pop(name, None)
    e.update(extra or {})
    return e


def start(brain: Path, *args: str, author: str = "brain", extra: dict | None = None, **kw) -> subprocess.Popen:
    if os.name == "nt":
        kw["creationflags"] = 0x08000000  # no console window from pythonw
    else:
        kw["start_new_session"] = True  # its own process group: killed as a whole
    try:
        return subprocess.Popen(["git", "-C", str(brain), *FIXED, *args], env=env(author, extra), **kw)
    except OSError as e:
        raise GitError(f"git not found ({e.__class__.__name__})") from e


def kill(p: subprocess.Popen) -> None:
    """The process and those it started: git's network helper holds our pipe open, so ending git alone would not end the
    wait (a session start hung for 45 s)."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=0x08000000)
    else:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
    p.kill()


def run(brain: Path, *args: str, timeout: float = LOCAL_TIMEOUT, check: bool = True, author: str = "brain",
        data: bytes | None = None, extra: dict | None = None) -> subprocess.CompletedProcess:
    """git -C brain args; stdout/stderr as bytes. check: raise GitError on a non-zero exit."""
    p = start(brain, *args, author=author, extra=extra, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
              stdin=subprocess.DEVNULL if data is None else subprocess.PIPE)
    try:
        out, err = p.communicate(data, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        kill(p)
        try:
            p.communicate(timeout=5)
        except (subprocess.TimeoutExpired, ValueError, OSError):
            pass
        raise GitError(f"git {name(args)} timed out after {timeout:.0f} s") from e
    except BaseException:
        kill(p)
        raise
    if check and p.returncode != 0:
        raise GitError(f"git {name(args)}: {reason((err or out).decode('utf-8', 'replace')) or 'exit ' + str(p.returncode)}")
    return subprocess.CompletedProcess(args, p.returncode, out, err)


def reason(err: str) -> str:
    """Why git failed, on one line: its last lines, without the advice after them ("and the repository exists." alone says
    nothing; ssh says why before it). Without names of private files: hidden line by line, where a name ends."""
    said = [x.strip() for x in err.splitlines() if x.strip()]
    for noise in (ADVICE, UNREAD):  # from the least telling on, as long as something is left
        said = [x for x in said if not x.startswith(noise)] or said
    return "; ".join(fsUtil.hidePrivate(x) for x in said[-REASON_LINES:])


def name(args) -> str:
    """The git command among args (the settings before it left out)."""
    return next((a for i, a in enumerate(args) if a != "-c" and (i == 0 or args[i - 1] != "-c")), "?")


def net(brain: Path, *args: str, timeout: float = NET_TIMEOUT, **kw) -> subprocess.CompletedProcess:
    """A command that talks to the remote: gives up on a dead line, not on a slow one."""
    return run(brain, *(SLOW_PUSH if args[0] == "push" else SLOW), *args, timeout=timeout, extra={} if ownSsh(str(brain)) else {"GIT_SSH_COMMAND": SSH}, **kw)


@functools.lru_cache
def ownSsh(brain: str) -> bool:
    """The user set how git calls ssh."""
    return bool(os.environ.get("GIT_SSH_COMMAND") or text(Path(brain), "config", "core.sshCommand", check=False))


def text(brain: Path, *args: str, **kw) -> str:
    return run(brain, *args, **kw).stdout.decode("utf-8", "replace").strip()


def ok(brain: Path, *args: str, **kw) -> bool:
    return run(brain, *args, check=False, **kw).returncode == 0


def names(raw: bytes) -> list[str]:
    """A -z list of file names; one that is not UTF-8 (Linux) survives the way back to git (lines())."""
    return [x.decode("utf-8", "surrogateescape") for x in raw.split(b"\0") if x]


def lines(items) -> bytes:
    """Names (or other lines) as git's -z input."""
    return b"".join(x.encode("utf-8", "surrogateescape") + b"\0" for x in items)
