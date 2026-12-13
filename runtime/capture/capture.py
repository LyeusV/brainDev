"""brain capture: put a link, file or text into the brain's inbox/ as a card.

  brain capture <url|file|text> [--why W]   no value: take it from the clipboard
  brain capture --ask                       show what will be captured, ask "why?" (used by the hotkey)

Card: inbox/<camelCaseTitle>.md with frontmatter type/source/captured/why/trust/status. Captured text is
untrusted: invisible characters are removed and the raw text sits between two marker lines with a random id
(it cannot fake the end marker). A title that is a reserved Windows name (con, nul ...) gets a prefix.
The AI reads and files it later ("process the inbox", brain-process-inbox skill).
"""

import html
import json
import re
import secrets
import subprocess
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from core import fsUtil
from safety import secretScan, textClean

MAX_NAME = 40
BIG_FILE = 20 * 1024 * 1024
TITLE_TIMEOUT = 5
TURKISH = str.maketrans("çğıİöşüÇĞÖŞÜ", "cgiIosuCGOSU")


def camelName(text: str, fallback: str = "capture") -> str:
    text = unicodedata.normalize("NFKD", text.translate(TURKISH))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)  # keep existing camelCase word breaks
    words = [w.lower() for w in re.split(r"[^A-Za-z0-9]+", text) if w]
    name = ""
    for i, w in enumerate(words):
        part = w if i == 0 else w.capitalize()
        if len(name) + len(part) > MAX_NAME:
            break
        name += part
    if not name or name[0].isdigit() or fsUtil.badName(name):  # badName: con, nul, aux ... (Windows)
        name = fallback + name[:1].upper() + name[1:] if name else fallback
    return name[:MAX_NAME]


def uniquePath(folder: Path, stem: str, ext: str) -> Path:
    path, n = folder / f"{stem}{ext}", 2
    while path.exists():
        path, n = folder / f"{stem}{n}{ext}", n + 1
    return path


def youtubeId(url: str) -> str | None:
    p = urlsplit(url)
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.").removeprefix("music.")
    if host == "youtu.be":
        return p.path.strip("/").split("/")[0] or None
    if host == "youtube.com":
        if p.path == "/watch":
            return (parse_qs(p.query).get("v") or [None])[0]
        m = re.match(r"^/(shorts|live|embed)/([^/?#]+)", p.path)
        return m.group(2) if m else None
    return None


def normUrl(url: str) -> str:
    vid = youtubeId(url)
    if vid:
        return f"youtube:{vid}"
    p = urlsplit(url.strip())
    query = urlencode([(k, v) for k, vs in parse_qs(p.query).items() for v in vs if not k.startswith("utm_")])
    return urlunsplit((p.scheme.lower(), p.netloc.lower().removeprefix("www."), p.path.rstrip("/"), query, ""))


def _get(url: str, limit: int = 300_000) -> str | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (brain capture)"})
        with urllib.request.urlopen(req, timeout=TITLE_TIMEOUT) as r:
            return r.read(limit).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except Exception:
        return None


def fetchTitle(url: str) -> str | None:
    vid = youtubeId(url)
    if vid:  # YouTube pages hide the title; its oEmbed endpoint gives it
        data = _get("https://www.youtube.com/oembed?format=json&url="
                    + urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}", safe=""))
        try:
            return json.loads(data)["title"] if data else None
        except (ValueError, KeyError):
            return None
    raw = _get(url)
    if not raw:
        return None
    m = re.search(r"<title[^>]*>(.*?)</title>", raw, re.S | re.I)
    if not m:
        return None
    title = re.sub(r"\s+", " ", html.unescape(m.group(1))).strip()
    return re.sub(r"\s+-\s+YouTube$", "", title) or None


def findCard(brain: Path, url: str) -> Path | None:
    """Existing card with the same source, anywhere in the brain."""
    key = normUrl(url)
    for md in brain.rglob("*.md"):
        if any(part.startswith(".") for part in md.relative_to(brain).parts):
            continue
        try:
            head = fsUtil.readText(md)[:1500]
        except (OSError, UnicodeDecodeError):
            continue
        m = re.search(r"^source: (\S+)$", head, re.M)
        if m and m.group(1).startswith("http") and normUrl(m.group(1)) == key:
            return md
    return None


def readClipboard() -> str | None:
    """Clipboard as text: copied files first (one path per line), else text."""
    if sys.platform != "win32":
        return None
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "$f=Get-Clipboard -Format FileDropList -ErrorAction SilentlyContinue;"
              "if($f){$f|%{$_.FullName}}else{Get-Clipboard -Raw}")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True)
    text = r.stdout.decode("utf-8", "replace").strip()
    return text or None


def kindOf(value: str) -> str:
    if re.match(r"^https?://\S+$", value):
        return "link"
    if "\n" not in value and len(value) < 260 and Path(value).is_file():
        return "file"
    return "text"


def card(source: str, title: str, why: str, extra: str = "", body: str = "") -> str:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = ["---", "type: capture", f"source: {source}", f"captured: {stamp}", f"why: {why}", "trust: untrusted"]
    if extra:
        lines.append(extra)
    lines += ["status: new", "---", f"# {title}", ""]
    return "\n".join(lines) + (body.rstrip() + "\n" if body else "")


def fenced(text: str) -> str:
    """Raw captured text between marker lines; the random id means the text cannot close the block itself."""
    tag = secrets.token_hex(4)
    return f"<!-- untrusted {tag} start -->\n{text.rstrip()}\n<!-- untrusted {tag} end -->\n"


def addWhy(brain: Path, path: Path, why: str) -> None:
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    text = fsUtil.readText(path).rstrip("\n")
    fsUtil.atomicWrite(path, f"{text}\n\n- captured again {stamp}: {why}\n", root=brain)


def capture(brain: Path, value: str, why: str = "", yes: bool = False) -> str:
    """Capture one value; return a one-line result."""
    inbox = brain / "inbox"
    inbox.mkdir(exist_ok=True)
    value = value.strip()
    kind = kindOf(value)

    if kind == "link":
        existing = findCard(brain, value)
        if existing:
            if why:
                addWhy(brain, existing, why)
                return f"already captured, added why: {existing.relative_to(brain).as_posix()}"
            return f"already captured: {existing.relative_to(brain).as_posix()}"
        title = textClean.clean(fetchTitle(value) or urlsplit(value).netloc + urlsplit(value).path)
        path = uniquePath(inbox, camelName(title), ".md")
        fsUtil.atomicWrite(path, card(value, title, why), root=brain)

    elif kind == "file":
        src = Path(value)
        size = src.stat().st_size
        if size > BIG_FILE and not yes:
            return f"error: {src.name} is {size // 1024 // 1024} MB (over 20 MB). Use --yes to capture anyway."
        stem = camelName(src.stem, "file")
        copy = uniquePath(inbox, stem, src.suffix.lower())
        fsUtil.copyFile(src, copy, root=brain)
        path = uniquePath(inbox, copy.stem, ".md")
        fsUtil.atomicWrite(path, card(str(src), src.name, why, f"file: {copy.name}"), root=brain)

    else:
        kinds = secretScan.scan(value)
        if kinds and not yes:
            return f"error: this looks like a secret ({', '.join(kinds)}); not captured. Use --yes to capture anyway."
        value = textClean.clean(value)
        first = value.splitlines()[0][:60]
        path = uniquePath(inbox, camelName(first, "note"), ".md")
        fsUtil.atomicWrite(path, card("text", first, why, body=fenced(value)), root=brain)

    return f"captured {kind}: {path.relative_to(brain).as_posix()}"


def run(brain: Path, value: str | None, why: str, ask: bool, yes: bool) -> None:
    try:
        if value is None:
            value = readClipboard()
            if not value:
                raise SystemExit("error: clipboard is empty. Copy a link, text or file first.")
        values = [v for v in value.splitlines() if v.strip()] if all(
            Path(v.strip()).is_file() for v in value.splitlines() if v.strip()) else [value]
        if ask:
            preview = value if len(value) < 300 else value[:300] + " ..."
            print(f"capture to {brain / 'inbox'}:\n  {preview}\n")
            why = input("why? (Enter to skip): ").strip()
        for v in values:
            try:
                print(capture(brain, v, why, yes))
            except fsUtil.WriteRefused as e:
                raise SystemExit(f"error: not captured, {e}")
        if ask:
            time.sleep(2)
    except SystemExit as e:
        print(e)
        if ask:
            input("press Enter to close")
        sys.exit(1)
