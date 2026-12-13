"""brain capture: put a link, file or text into the brain's inbox/ as a card.

  brain capture <url|file|text> [--note N]  no value: take it from the clipboard
  brain capture --ask                       small window (window.py): preview, note, Save/Cancel (used by the hotkey)

Card: inbox/<camelCaseTitle>.md with frontmatter type/source/captured/why/trust/status. Captured text is
untrusted: invisible characters are removed and the raw text sits between two marker lines with a random id
(it cannot fake the end marker). Text over RAW_CHARS goes to inbox/.raw/<card name>.md (frontmatter
usedIn: [], filled when used); the card keeps a short preview and links it. A title that is a reserved Windows
name (con, nul ...) gets a prefix. Links are stored canonical (canonicalUrl); the same link again appends a
dated line to its card. Secrets and odd links only warn (warnings()); the user decides.
The AI reads and files it later ("process the inbox", brain-process-inbox skill).
"""

import html
import ipaddress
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
RAW_CHARS = 2000  # captured text longer than this goes to inbox/.raw/
PREVIEW_CHARS = 300
TRACKING = {"fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "igshid", "igsh", "si", "mc_cid",
            "mc_eid", "_hsenc", "_hsmi", "mkt_tok", "ref_src"}  # plus every utm_*
LOCAL_NAMES = ("localhost", ".localhost", ".local", ".lan", ".internal", ".home", ".corp", ".intranet")
LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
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


def _query(query: str) -> str:
    """Query without tracking parameters, the rest unchanged (order and encoding kept)."""
    keep = [part for part in query.split("&") if part
            and not (k := urllib.parse.unquote_plus(part.split("=", 1)[0]).lower()).startswith("utm_")
            and k not in TRACKING]
    return "&".join(keep)


def canonicalUrl(url: str) -> str:
    """The link as stored: lowercase scheme and host, no default port, no tracking parameters, no trailing
    slash (except the bare host), no #fragment (except #/ and #! app routes); YouTube -> youtube.com/watch?v=ID."""
    url = url.strip()
    vid = youtubeId(url)
    if vid:
        return f"https://www.youtube.com/watch?v={vid}"
    p = urlsplit(url)
    scheme = p.scheme.lower()
    host = (p.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    try:
        port = p.port
    except ValueError:
        port = None
    if port and (scheme, port) not in (("http", 80), ("https", 443)):
        host += f":{port}"
    path = p.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    fragment = p.fragment if p.fragment[:1] in ("/", "!") else ""
    return urlunsplit((scheme, host, path, _query(p.query), fragment))


def normUrl(url: str) -> str:
    """Key that says two links are the same capture: canonical, http = https, www. dropped."""
    canon = canonicalUrl(url)
    vid = youtubeId(canon)
    if vid:
        return f"youtube:{vid}"
    p = urlsplit(canon)
    return urlunsplit(("https", p.netloc.removeprefix("www."), "" if p.path == "/" else p.path, p.query, p.fragment))


def urlProblem(url: str) -> str | None:
    """Syntax check only (no network): None if the link is a well formed http(s) link, else the reason."""
    if any(c.isspace() or ord(c) < 32 or c == "\\" for c in url):
        return "spaces, control characters or a backslash"
    p = urlsplit(url)
    if p.scheme.lower() not in ("http", "https"):
        return "only http and https links"
    try:
        port = p.port
    except ValueError:
        return "bad port"
    if port == 0:
        return "bad port"
    host = (p.hostname or "").rstrip(".")
    if not host:
        return "no host"
    try:
        ipaddress.ip_address(host)
        return None
    except ValueError:
        pass
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return "bad host name"
    labels = host.split(".")
    if not all(LABEL.match(label) for label in labels):
        return "bad host name"
    if len(labels) > 1 and labels[-1].isdigit():
        return "bad host name (looks like a broken IP address)"
    return None


def isLocal(url: str) -> bool:
    """Local or private address (localhost, .local, 10.x, 192.168.x ...): the title is not fetched."""
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return host == "localhost" or host.endswith(LOCAL_NAMES)


def hasLogin(url: str) -> bool:
    p = urlsplit(url)
    return p.username is not None or p.password is not None


def stripLogin(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit(p._replace(netloc=p.netloc.rsplit("@", 1)[-1]))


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
        parts = md.relative_to(brain).parts
        if any(part.startswith(".") for part in parts) or parts[0] in ("trash", "private"):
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
    """Captured again: a dated line (with the new note, if any) at the end of the card."""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    text = fsUtil.readText(path).rstrip("\n")
    fsUtil.atomicWrite(path, f"{text}\n\n- captured again {stamp}" + (f": {why}" if why else "") + "\n", root=brain)


def warnings(value: str) -> list[str]:
    """What the user should know before saving (secrets, odd links). Only warnings: saving is still allowed."""
    value = value.strip()
    out = [f"possible {kind} (the brain will keep it; save only if that is fine)" for kind in secretScan.scan(value)]
    if kindOf(value) == "link":
        if problem := urlProblem(value):
            out.append(f"not a valid link ({problem}): it is saved as text")
        else:
            if hasLogin(value):
                out.append("link has a user name or password: it is removed from the saved link")
            if isLocal(value):
                out.append("local or private address: the page title is not fetched")
    return out


def _freePair(inbox: Path, stem: str) -> tuple[Path, Path]:
    """Card path and raw path whose names are both free."""
    path, n = inbox / f"{stem}.md", 2
    while path.exists() or (inbox / ".raw" / path.name).exists():
        path, n = inbox / f"{stem}{n}.md", n + 1
    return path, inbox / ".raw" / path.name


def captureText(brain: Path, inbox: Path, value: str, why: str) -> Path:
    value = textClean.clean(value)
    first = value.splitlines()[0][:60]
    if secretScan.scan(first):  # the first line names the card: keep a secret out of the file name and heading
        first = "Text with possible secret"
    if len(value) <= RAW_CHARS:
        path = uniquePath(inbox, camelName(first, "note"), ".md")
        fsUtil.atomicWrite(path, card("text", first, why, body=fenced(value)), root=brain)
        return path
    fsUtil.check(inbox / ".raw", brain)  # no folder made through a link leading out of the brain
    (inbox / ".raw").mkdir(exist_ok=True)
    path, raw = _freePair(inbox, camelName(first, "note"))
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    rawText = "\n".join(["---", "type: raw", f"card: \"[[{path.stem}]]\"", f"captured: {stamp}", "trust: untrusted",
                         "usedIn: []", "---", ""]) + fenced(value)
    fsUtil.atomicWrite(raw, rawText, root=brain)
    preview = value[:PREVIEW_CHARS].rstrip() + " ..."
    body = fenced(preview) + f"\nFull text ({len(value)} characters): [.raw/{raw.name}](.raw/{raw.name})\n"
    fsUtil.atomicWrite(path, card("text", first, why, f"raw: inbox/.raw/{raw.name}", body=body), root=brain)
    return path


def capture(brain: Path, value: str, why: str = "", yes: bool = False) -> str:
    """Capture one value; return a one-line result. Warnings (warnings()) are the caller's job."""
    inbox = brain / "inbox"
    inbox.mkdir(exist_ok=True)
    value = value.strip()
    kind = kindOf(value)
    if kind == "link" and urlProblem(value):
        kind = "text"

    if kind == "link":
        existing = findCard(brain, value)
        if existing:
            addWhy(brain, existing, why)
            return f"already captured, added a dated line: {existing.relative_to(brain).as_posix()}"
        local = isLocal(value)
        url = canonicalUrl(stripLogin(value))
        title = textClean.clean((None if local else fetchTitle(url)) or urlsplit(url).netloc + urlsplit(url).path)
        path = uniquePath(inbox, camelName(title), ".md")
        fsUtil.atomicWrite(path, card(url, title, why), root=brain)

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
        path = captureText(brain, inbox, value, why)

    return f"captured {kind}: {path.relative_to(brain).as_posix()}"


def splitValues(value: str) -> list[str]:
    """Several copied files: one capture each; anything else: one capture."""
    lines = [v.strip() for v in value.splitlines() if v.strip()]
    return lines if lines and all(Path(v).is_file() for v in lines) else [value]


def askConsole(preview: str, warns: list[str], brain: Path) -> str | None:
    """No window available: the same questions in the console. None = cancelled (Ctrl+C)."""
    print(f"capture to {brain / 'inbox'}:\n  {preview}\n")
    for w in warns:
        print(f"warning: {w}")
    try:
        return input("why? (Enter to skip, Ctrl+C to cancel): ").strip()
    except (KeyboardInterrupt, EOFError):
        return None


def run(brain: Path, value: str | None, why: str, ask: bool, yes: bool) -> None:
    from capture import window
    try:
        if value is None:
            value = readClipboard()
            if not value:
                raise SystemExit("error: clipboard is empty. Copy a link, text or file first.")
        values = splitValues(value)
        warns = [w for v in values for w in warnings(v)]
        if ask:
            preview = window.preview(values)
            try:
                why = window.ask(preview, warns, brain / "inbox")
            except window.Unavailable:
                why = askConsole(preview, warns, brain)
            if why is None:
                print("cancelled, nothing saved")
                return
        else:
            for w in warns:
                print(f"warning: {w}", file=sys.stderr)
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
