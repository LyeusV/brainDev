"""Does an update leave exactly what a new install makes? (user, 2026-12-22: an update must never leave junk behind.)

  python tools/updateCheck.py [old] [new]   git refs; old: the version to update from (default: the last release tag, else
                                            HEAD~1), new: default the files here

A brain is made from the old version with a few notes and updated the way users do it: its own `brain update` downloads the
new version (from a small server here that answers like GitHub). Then it is compared with a new brain of the new version:
no file more, none less, none different, and the notes unchanged. tools/release.py --publish runs it and
refuses to publish when something differs. A difference means: this version needs a cleanup or migration step in deploy.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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


def packed(source: Path, version: str = "") -> bytes:
    """An archive like the one GitHub makes of a tag: everything in one top folder."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for part in PARTS:
            for f in ([source / part] if (source / part).is_file() else sorted((source / part).rglob("*"))):
                if f.is_file() and "__pycache__" not in f.parts:
                    text = f"{version}\n".encode() if version and part == "VERSION" else f.read_bytes()
                    z.writestr(f"LyeusV-brainDev-0abc123/{f.relative_to(source).as_posix()}", text)
    return out.getvalue()


@contextmanager
def github(answers: dict):
    """A server that gives answers[path] (bytes, no entry: 404); yields its address."""
    class Site(BaseHTTPRequestHandler):
        def do_GET(self):
            body = answers.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()


def latest(version: str, base: str) -> bytes:
    """GitHub's answer for the newest release, as far as brain reads it."""
    return json.dumps({"tag_name": f"v{version}", "zipball_url": f"{base}/zipball/v{version}"}).encode()


def brain(runtime: Path, *args: str, data: Path, api: str = "") -> None:
    env = {**os.environ, "LOCALAPPDATA": str(data), "BRAIN_NO_SERVICE": "1", "BRAIN_NO_BACKGROUND": "1", "PYTHONDONTWRITEBYTECODE": "1",
           "BRAIN_RELEASE_API": api}
    r = subprocess.run([sys.executable, str(runtime / "brain.py"), *args], env=env, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"error: brain {' '.join(args)} failed: {(r.stdout + r.stderr).strip()[-600:]}")


def files(folder: Path) -> dict[str, bytes]:
    return {rel: p.read_bytes() for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts
            and (rel := p.relative_to(folder).as_posix()) not in STAMPED}


def compare(old: Path, new: Path, tmp: Path) -> list[str]:
    """Problems (empty: fine). Both brains are made at the same path: some hook files hold it."""
    target, data, got = tmp / "brain", tmp / "data", []
    version = (new / "VERSION").read_text(encoding="utf-8").strip()
    for first in (old, new):
        brain(first / "runtime", "init", str(target), data=data)
        for rel, text in NOTES.items():
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            (target / rel).write_bytes(text.encode())
        if first is old:
            answers: dict = {f"/zipball/v{version}": packed(new)}
            with github(answers) as base:
                answers["/latest"] = latest(version, base)
                brain(target / ".brain", "update", "--force", data=data, api=f"{base}/latest")
        got.append(files(target))
        shutil.rmtree(target)
    updated, fresh = got
    return [f"left behind by the update: {r}" for r in sorted(set(updated) - set(fresh))] \
        + [f"missing after the update: {r}" for r in sorted(set(fresh) - set(updated))] \
        + [f"differs from a new install: {r}" for r in sorted(set(fresh) & set(updated)) if fresh[r] != updated[r]]


def check(old: str = "", new: str = "") -> list[str]:
    ref = old or lastRelease()
    with tempfile.TemporaryDirectory() as tmp:
        source = unpack(new, Path(tmp) / "new") if new else ROOT
        problems = compare(unpack(ref, Path(tmp) / "old"), source, Path(tmp))
    print("\n".join(problems) if problems else f"update from {ref} leaves exactly a new install")
    return problems


if __name__ == "__main__":
    sys.exit(1 if check(*sys.argv[1:3]) else 0)
