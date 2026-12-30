"""What many tests begin with, made once for a whole run and copied for each test: a new brain, two synced machines. Making one starts
Python or git (a new brain 1.5 s, two machines 28 times git), a copy starts nothing. The copies are what the real commands make: it is
those commands that make the first one, and tests/suite/core/testReady.py compares a copy with a new one, file by file."""

import atexit
import json
import os
import shutil
import tempfile
import time
from pathlib import Path

from tests import helpers

KEY = "BRAIN_TESTS_READY"  # tools/test.py: one folder for all its processes


def _folder() -> Path:
    if KEY not in os.environ:
        os.environ[KEY] = tempfile.mkdtemp()
        atexit.register(shutil.rmtree, os.environ[KEY], True)
    return Path(os.environ[KEY])


def first(name: str, make) -> Path:
    """The folder `name`, made by make(folder) when it is not there yet. Several processes at once: each makes its own, one stays."""
    done = _folder() / name
    if not done.is_dir():
        own = Path(tempfile.mkdtemp(prefix="making-", dir=_folder()))
        make(own)
        naming = [p.relative_to(own).as_posix() for p in own.rglob("*") if p.is_file() and own.name.encode() in p.read_bytes()]
        (own / "made.json").write_text(json.dumps({"at": time.time(), "place": str(own), "naming": naming}), encoding="utf-8")
        try:
            own.rename(done)
        except OSError:
            if not done.is_dir():
                raise
            shutil.rmtree(own, ignore_errors=True)
    return done


def ways(path: Path) -> list[bytes]:
    """A path as files hold it: plain, in JSON and git's config, with slashes, in Git Bash's way."""
    text = str(path)
    found = [text.replace("\\", "\\\\"), text, path.as_posix()]
    if text[1:2] == ":":
        found.append("/" + text[0].lower() + path.as_posix()[2:])
    return [x.encode() for x in dict.fromkeys(found)]


def copy(done: Path, to: Path) -> dict:
    """Everything of a ready folder into `to`, which gets its own path in every file that named the folder it was made in."""
    made = json.loads((done / "made.json").read_text(encoding="utf-8"))
    shutil.copytree(done, to, ignore=lambda folder, names: ["made.json"] if folder == str(done) else [], dirs_exist_ok=True)
    place = Path(made["place"])
    for name in made["naming"]:
        data, file = (to / name).read_bytes(), to / name
        for old, new in zip(ways(place), ways(to)):
            data = data.replace(old, new)
        assert place.name.encode() not in data, f"{name} names the folder it was made in, in a way ready.py does not know"
        times = file.stat()
        file.write_bytes(data)
        os.utime(file, ns=(times.st_atime_ns, times.st_mtime_ns))
    return made


def brain(to: Path) -> None:
    """As `brain init <to>`. Tests of init itself, of its words or of what it leaves elsewhere run the command."""
    def make(own: Path) -> None:
        r = helpers.run("init", str(own))
        assert r.returncode == 0, r.stderr
    copy(first("newBrain", make), Path(to).resolve())
