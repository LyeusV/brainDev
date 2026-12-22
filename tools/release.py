"""Build brainUpdate<version>.zip (what `brain update` installs) from the committed files, and publish it.

  python tools/release.py            dist/brainUpdate<version>.zip (dist/ is not in git)
  python tools/release.py --publish  also makes the GitHub release v<version> with the zip (needs gh; outward-facing);
                                     refused when an update from the last release differs from a new install

The zip is HEAD's system files only (runtime, template, skills, README, VERSION): no tests, docs or web source, and
never a note. The same zip works by hand: brain update --source <zip or its folder>.
"""

import argparse
import io
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import updateCheck

ROOT = Path(__file__).resolve().parent.parent
PARTS = ["runtime", "template", "skills", "README.md", "VERSION"]


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True).stdout


def build(out: Path) -> Path:
    if git("status", "--porcelain", "--", *PARTS).strip():
        sys.exit("error: uncommitted changes in the released files; commit first")
    version = git("show", "HEAD:VERSION").decode().strip()
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"brainUpdate{version}.zip"
    with tarfile.open(fileobj=io.BytesIO(git("archive", "HEAD", *PARTS))) as tar, \
            zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for m in tar.getmembers():
            if m.isfile():
                z.writestr(zipfile.ZipInfo(m.name, (2020, 1, 1, 0, 0, 0)), tar.extractfile(m).read(), zipfile.ZIP_DEFLATED)
    print(path)
    return path


def publish(path: Path) -> None:
    version = path.stem.removeprefix("brainUpdate")
    if git("rev-list", "origin/main..HEAD").strip():
        sys.exit("error: HEAD is not pushed yet")
    git("fetch", "-q", "--tags", "origin")  # the last release, also one made on another machine
    if updateCheck.check():
        sys.exit("error: an update to this version leaves junk or misses files; fix deploy first")
    subject = git("log", "-1", "--format=%s").decode().strip()
    subprocess.run(["gh", "release", "create", f"v{version}", str(path), "--repo", "LyeusV/brainDev", "--target",
                    git("rev-parse", "HEAD").decode().strip(), "--title", f"brain {version}", "--notes", subject], check=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--publish", action="store_true")
    p.add_argument("--out", type=Path, default=ROOT / "dist")
    a = p.parse_args()
    made = build(a.out)
    if a.publish:
        publish(made)
