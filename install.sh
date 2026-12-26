#!/bin/sh
# Installs brain from its newest release (Linux):
#   curl -fsSL https://raw.githubusercontent.com/LyeusV/brainDev/main/install.sh | sh
# Another folder than ~/brain: ... | sh -s -- /path/to/brain
# BRAIN_NO_PATH=1: leaves out the short `brain` command. Downloads go to a temporary folder that is removed at the end.
set -eu

main() {
    target=${1:-${BRAIN_DIR:-$HOME/brain}}
    if ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        echo "error: brain needs python3, version 3.10 or newer" >&2
        exit 1
    fi
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    echo "downloading the newest brain ..."
    python3 - "$tmp" <<'PY'
import json, os, sys, urllib.request, zipfile
api = os.environ.get("BRAIN_RELEASE_API") or "https://api.github.com/repos/LyeusV/brainDev/releases/latest"
def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "brain"}), timeout=60)
try:
    with get(api) as r:
        url = next(a["browser_download_url"] for a in json.load(r)["assets"] if a["name"].endswith(".zip"))
    file = os.path.join(sys.argv[1], "brain.zip")
    with get(url) as r, open(file, "wb") as f:
        f.write(r.read())
    with zipfile.ZipFile(file) as z:
        z.extractall(os.path.join(sys.argv[1], "source"))
except (OSError, ValueError, KeyError, StopIteration, zipfile.BadZipFile) as e:
    sys.exit(f"error: the release could not be downloaded ({e or type(e).__name__})")
PY
    python3 "$tmp"/source/*/runtime/brain.py init "$target" </dev/null
    if [ -z "${BRAIN_NO_PATH:-}" ] && ! command -v brain >/dev/null 2>&1; then
        python3 "$target/.brain/brain.py" path on </dev/null || true
    fi
}

main "$@"
