"""Run git for the brain: never asks for anything (no prompt, no editor, no credential window), always times out."""

import os
import subprocess
from pathlib import Path

LOCAL_TIMEOUT = 60
NET_TIMEOUT = 20
EMPTY_TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"  # git's empty tree (sha1 repositories)


class GitError(Exception):
    """git failed or timed out; str() is git's own short message."""


def env(author: str) -> dict:
    e = dict(os.environ)
    e.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_EDITOR": "true",
              "GIT_SEQUENCE_EDITOR": "true", "GIT_MERGE_AUTOEDIT": "no", "LC_ALL": "C", "LANG": "C",
              "GIT_AUTHOR_NAME": author, "GIT_COMMITTER_NAME": author,
              "GIT_AUTHOR_EMAIL": "brain@local", "GIT_COMMITTER_EMAIL": "brain@local"})
    return e


def run(brain: Path, *args: str, timeout: float = LOCAL_TIMEOUT, check: bool = True, author: str = "brain",
        data: bytes | None = None) -> subprocess.CompletedProcess:
    """git -C brain args; stdout/stderr as bytes. check: raise GitError on a non-zero exit."""
    cmd = ["git", "-C", str(brain), "-c", "core.quotepath=false", "-c", "core.autocrlf=false",
           "-c", "merge.renames=false", *args]  # a note trashed on one side is a delete, not a rename (0.22.0)
    kw = {"creationflags": 0x08000000} if os.name == "nt" else {}  # no console window from pythonw
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout, env=env(author), input=data, **kw)
    except subprocess.TimeoutExpired as e:
        raise GitError(f"git {args[0]} timed out after {timeout:.0f} s") from e
    except OSError as e:
        raise GitError(f"git not found ({e.__class__.__name__})") from e
    if check and out.returncode != 0:
        msg = (out.stderr or out.stdout).decode("utf-8", "replace").strip().splitlines()
        raise GitError(f"git {args[0]}: {msg[-1] if msg else 'exit ' + str(out.returncode)}")
    return out


def text(brain: Path, *args: str, **kw) -> str:
    return run(brain, *args, **kw).stdout.decode("utf-8", "replace").strip()


def ok(brain: Path, *args: str, **kw) -> bool:
    return run(brain, *args, check=False, **kw).returncode == 0
