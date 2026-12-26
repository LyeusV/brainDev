#!/bin/sh
# Installs brain from its newest release (Linux):
#   curl -fsSL https://raw.githubusercontent.com/LyeusV/brainDev/main/install.sh | sh
# It asks for the folder (Enter: ~/brain). Without the question: ... | sh -s -- /path/to/brain
# BRAIN_NO_PATH=1: leaves out the short `brain` command. Downloads go to a temporary folder that is removed at the end.
set -eu

ask() {  # the script itself comes through stdin, so the answer is read from the terminal; without one: the default
    target=$HOME/brain
    (: </dev/tty) 2>/dev/null || return 0
    while :; do
        printf 'Folder for your brain [%s]: ' "$HOME/brain" >/dev/tty
        IFS= read -r answer </dev/tty || return 0
        case $answer in
            '') target=$HOME/brain ;;
            '~/'*) target=$HOME/${answer#??} ;;
            *) target=$answer ;;
        esac
        [ -e "$target" ] || return 0
        [ -d "$target" ] && [ -z "$(ls -A "$target")" ] && return 0
        echo "$target is not empty, choose a new or empty folder (Ctrl+C: stop)" >/dev/tty
    done
}

main() {
    target=${1:-${BRAIN_DIR:-}}
    if ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
        echo "error: brain needs python3, version 3.10 or newer" >&2
        exit 1
    fi
    [ -n "$target" ] || ask
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    trap 'exit 1' HUP INT TERM
    echo "downloading the newest brain ..."
    python3 -I - "$tmp" <<'PY'  # -I: nothing from the current folder (a json.py in Downloads) is run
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
