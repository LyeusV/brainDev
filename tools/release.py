"""Publish a new version as a GitHub release; `brain update` installs the newest one.

  python tools/release.py            only checks: could this commit be published?
  python tools/release.py --publish  makes the release v<VERSION> of HEAD (needs gh; outward-facing: only when the user says so)

Nothing is packed here: brains download the source archive GitHub makes of the release's tag. Refused when: something is
not committed or not pushed, the version is published already, or an update from the last release differs from a new install.
"""

import argparse
import subprocess
import sys
from pathlib import Path

import updateCheck

ROOT = Path(__file__).resolve().parent.parent


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True, text=True, encoding="utf-8").stdout.strip()


def problems(version: str) -> list[str]:
    if git("status", "--porcelain"):
        return ["uncommitted changes; commit first"]
    git("fetch", "-q", "--tags", "origin")  # the last release, also one made on another machine
    if git("rev-list", "origin/main..HEAD"):
        return ["HEAD is not pushed yet"]
    if git("tag", "--list", f"v{version}"):
        return [f"v{version} is published already; raise VERSION"]
    if updateCheck.check(new="HEAD"):
        return ["an update to this version leaves junk or misses files; fix deploy first"]
    return []


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--publish", action="store_true")
    a = p.parse_args()
    version = git("show", "HEAD:VERSION")
    if found := problems(version):
        sys.exit(f"error: {found[0]}")
    if not a.publish:
        sys.exit(print(f"{version} can be published: add --publish"))
    subprocess.run(["gh", "release", "create", f"v{version}", "--repo", "LyeusV/brainDev", "--target", git("rev-parse", "HEAD"),
                    "--title", f"brain {version}", "--notes", git("log", "-1", "--format=%s")], check=True)
