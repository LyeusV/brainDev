"""Publish a new version as a GitHub release; `brain update` installs the newest one.

  python tools/release.py            only checks: could this commit be published?
  python tools/release.py --publish  makes the release v<VERSION> of HEAD (needs gh; outward-facing: only when the user says so)

The release's text is the version's part of CHANGELOG.md, with the parts of the versions since the last release that were never
published themselves. People download
LyeusV-brainDev-<version>.zip, packed here from the commit (GitHub gives its own source archives a fixed name: brainDev-<version>);
`brain update` reads the source archive GitHub makes of the release's tag. Refused when: something is
not committed or not pushed, the tests on GitHub (Windows and Linux) are not finished and green for exactly this commit,
CHANGELOG.md has no part for the version, the version is published already, or an update from the last release differs from a new install.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import updateCheck

ROOT = Path(__file__).resolve().parent.parent
REPO = "LyeusV/brainDev"
WORKFLOW = "test"  # .github/workflows/test.yml: this one must have run; others only must not be red


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, check=True, text=True, encoding="utf-8").stdout.strip()


def notes(version: str, text: str) -> str:
    """The text under `## <version>` in CHANGELOG.md ("" when there is none)."""
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            on = line[3:].split(" ")[0] == version
        elif on:
            out.append(line)
    return "\n".join(out).strip()


def since(last: str, version: str, text: str) -> str:
    """The text of a release: what changed after the last one. Versions in between were not published: each with its own heading."""
    names = [line[3:].split(" ")[0] for line in text.splitlines() if line.startswith("## ")]
    new = names[names.index(version):names.index(last) if last in names else names.index(version) + 1]
    if len(new) < 2:
        return notes(version, text)
    first, *rest = notes(version, text).split("\n\n", 1)
    if not first.startswith("Update with"):
        first, rest = "", [notes(version, text)]
    return "\n\n".join(filter(None, [first, f"### {version}", *rest, *(f"### {n}\n\n{notes(n, text)}" for n in new[1:])]))


def lastRelease() -> str:
    tags = [t[1:] for t in git("tag", "--list", "v*").splitlines() if all(p.isdigit() for p in t[1:].split("."))]
    return max(tags, key=lambda t: [int(p) for p in t.split(".")], default="")


def pack(version: str, folder: Path, ref: str = "HEAD") -> Path:
    """LyeusV-brainDev-<version>.zip of ref in folder, everything in one top folder of the same name."""
    name = f"LyeusV-brainDev-{version}"
    git("archive", "--format=zip", f"--prefix={name}/", "-o", str(folder / f"{name}.zip"), ref)
    return folder / f"{name}.zip"


def testsOnGitHub(commit: str) -> str:
    """"" when the newest run of every workflow for this commit is finished and green, else what is wrong."""
    try:
        r = subprocess.run(["gh", "run", "list", "--repo", REPO, "--commit", commit, "--limit", "50", "--json",
                            "headSha,status,conclusion,workflowName,url"], capture_output=True, text=True, encoding="utf-8")
        found = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError):
        found, r = None, None
    if not isinstance(found, list):
        return f"gh could not read the test runs on GitHub ({(r.stderr.strip() if r else '') or 'is gh installed?'}); try gh auth status"
    newest = {}
    for run in found:  # newest first
        if run.get("headSha") == commit:
            newest.setdefault(run.get("workflowName"), run)
    if WORKFLOW not in newest:
        return f"GitHub has no test run of {commit[:7]}; push it (or start the tests there) and wait until they are green"
    for run in newest.values():
        if run.get("status") != "completed":
            return f"the tests of {commit[:7]} still run on GitHub: {run.get('url')} (gh run watch); try again when they are green"
    for run in newest.values():
        if run.get("conclusion") != "success":
            return f"the tests of {commit[:7]} are red on GitHub ({run.get('conclusion')}): {run.get('url')}"
    return ""


def problems(version: str) -> list[str]:
    if git("status", "--porcelain"):
        return ["uncommitted changes; commit first"]
    if not notes(version, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")):
        return [f"CHANGELOG.md has no part for {version}; write what changed for users"]
    git("fetch", "-q", "--tags", "origin")  # the last release, also one made on another machine
    if git("rev-list", "origin/main..HEAD"):
        return ["HEAD is not pushed yet"]
    if wrong := testsOnGitHub(git("rev-parse", "HEAD")):
        return [wrong]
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
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["gh", "release", "create", f"v{version}", str(pack(version, Path(tmp))), "--repo", REPO,
                        "--target", git("rev-parse", "HEAD"), "--title", f"brain {version}", "--notes-file", "-"],
                       input=since(lastRelease(), version, git("show", "HEAD:CHANGELOG.md")), text=True, encoding="utf-8", check=True)
