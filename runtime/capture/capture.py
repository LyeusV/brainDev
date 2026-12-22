"""brain capture: put a link, file or text into the brain's inbox/ as a card.

  brain capture <url|file|text> [--note N]  no value: take it from the clipboard
  brain capture --ask                       the capture window (window.py; the hotkey opens the same window)

Card: inbox/<camelCaseTitle>.md with frontmatter type/source/captured/why/trust/status. Captured text is
untrusted: invisible characters are removed and the raw text sits between two marker lines with a random id
(it cannot fake the end marker). Text over RAW_CHARS goes to inbox/.raw/<card name>.md (frontmatter
usedIn: [], filled when used); the card keeps a short preview and names its path. A title that is a reserved
Windows name (con, nul ...) gets a prefix. Links are stored canonical (canonicalUrl); the same link again appends
a dated line to its card while it is in inbox/, else a new inbox card links the filed note. Frontmatter values
are one line, quoted when needed (yamlValue): outside text cannot end the frontmatter. Secrets and odd links only
warn (warnings()); the user decides.
The AI reads and files it later ("process the inbox", brain-process-inbox skill).
"""

import html
import ipaddress
import json
import re
import secrets
import shutil
import ssl
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from core import fsUtil, names
from safety import secretScan, textClean

MAX_NAME = 40
RAW_CHARS = 2000  # captured text longer than this goes to inbox/.raw/
PREVIEW_CHARS = 300
TRACKING = {"fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "igshid", "igsh", "si", "mc_cid",
            "mc_eid", "_hsenc", "_hsmi", "mkt_tok", "ref_src"}  # plus every utm_*
LOCAL_NAMES = ("localhost", ".localhost", ".local", ".lan", ".internal", ".home", ".corp", ".intranet")
LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
BIG_FILE = 20 * 1024 * 1024  # asked about before it is copied
BIG_TEXT = 5 * 1024 * 1024  # warnings() scans only this much of a huge clipboard text
TITLE_TIMEOUT = 5
TITLE_CHARS = 60  # a text capture's title: its first line, cut at a space
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
FRONT_KEYS = re.compile(r"\A---\n(.*?)\n---\n", re.S)
PLAIN = re.compile(r"^[A-Za-z0-9_/(][^\n]*$")
YAML_WORDS = {"true", "false", "yes", "no", "on", "off", "null", "y", "n"}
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


def cardPath(inbox: Path, title: str = "") -> Path:
    """A new card: inbox/capture-<date>.md (core/names.py), the name free in inbox/.raw/ too. What it is about
    is in the card."""
    return journaled(inbox.parent, names.claim(inbox, "capture", inbox.parent), new=True)


def journaled(brain: Path, path: Path, new: bool = False) -> Path:
    """Keep the file for `brain undo` when an agent or the web page captures (never stops the capture)."""
    try:
        from undo import journal  # noqa: PLC0415
        journal.fromEnvironment(brain, [path.relative_to(brain).as_posix()], new)
    except Exception:
        pass
    return path


def uniquePath(folder: Path, stem: str, ext: str) -> Path:
    path, n = folder / f"{stem}{ext}", 2
    while path.exists():
        path, n = folder / f"{stem}{n}{ext}", n + 1
    return path


def oneLine(text: str) -> str:
    """Invisible and control characters removed, every whitespace run (newlines too) one space."""
    return " ".join(textClean.clean(str(text)).split())


def yamlValue(text: str) -> str:
    """A frontmatter value that stays one line and valid YAML: plain when safe, else a JSON string."""
    text = oneLine(text)
    plain = (PLAIN.match(text) and ": " not in text and " #" not in text and not text.endswith(":")
             and text.lower() not in YAML_WORDS and not text[0].isdigit())
    return text if plain or not text else json.dumps(text, ensure_ascii=False)


def youtubeId(url: str) -> str | None:
    """The video id, decoded and checked (letters, digits, _ and - only); anything else is not a YouTube id."""
    p = urlsplit(url)
    host = p.netloc.lower().removeprefix("www.").removeprefix("m.").removeprefix("music.")
    vid = None
    if host == "youtu.be":
        vid = urllib.parse.unquote(p.path.strip("/").split("/")[0])
    elif host == "youtube.com":
        if p.path == "/watch":
            vid = (parse_qs(p.query).get("v") or [None])[0]
        elif m := re.match(r"^/(shorts|live|embed)/([^/?#]+)", p.path):
            vid = urllib.parse.unquote(m.group(2))
    return vid if vid and YOUTUBE_ID.match(vid) else None


def _query(query: str) -> str:
    """Query without tracking parameters, the rest unchanged (order and encoding kept)."""
    keep = [part for part in query.split("&") if part
            and not (k := urllib.parse.unquote_plus(part.split("=", 1)[0]).lower()).startswith("utm_")
            and k not in TRACKING]
    return "&".join(keep)


def canonicalUrl(url: str) -> str:
    """The link as stored: lowercase scheme and host, no default port, no tracking parameters, no trailing
    slash (except the bare host), #fragment kept; YouTube -> youtube.com/watch?v=ID."""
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
    return urlunsplit((scheme, host, path, _query(p.query), p.fragment))


def normUrl(url: str) -> str:
    """Key that says two links are the same capture: canonical, http = https, www. dropped, no #fragment
    (except #/ and #! app routes)."""
    canon = canonicalUrl(url)
    vid = youtubeId(canon)
    if vid:
        return f"youtube:{vid}"
    p = urlsplit(canon)
    fragment = p.fragment if p.fragment[:1] in ("/", "!") else ""
    return urlunsplit(("https", p.netloc.removeprefix("www."), "" if p.path == "/" else p.path, p.query, fragment))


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
    """Local or private address (localhost, router, .local, 10.x, 192.168.x ...): the title is not fetched."""
    host = (urlsplit(url).hostname or "").rstrip(".").lower()
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return "." not in host or host.endswith(LOCAL_NAMES)  # one label (router, nas): local name


def hasLogin(url: str) -> bool:
    p = urlsplit(url)
    return p.username is not None or p.password is not None


def stripLogin(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit(p._replace(netloc=p.netloc.rsplit("@", 1)[-1]))


USER_AGENT = "Mozilla/5.0 (brain capture)"


def _get(url: str, limit: int = 300_000) -> str | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TITLE_TIMEOUT) as r:
            return r.read(limit).decode(r.headers.get_content_charset() or "utf-8", "replace")
    except urllib.error.URLError as e:
        # A site that sends an incomplete certificate chain: Python's store cannot verify it, curl
        # (Windows: the system store, which fetches missing intermediates) can. Still verified.
        return _curl(url, limit) if isinstance(e.reason, ssl.SSLCertVerificationError) else None
    except Exception:
        return None


def _curl(url: str, limit: int) -> str | None:
    """The page through curl, certificate still checked; None when curl is missing or fails."""
    exe = shutil.which("curl")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "-sSL", "--proto", "=http,https", "--max-time", str(TITLE_TIMEOUT),
                            "-A", USER_AGENT, "--url", url], capture_output=True, timeout=TITLE_TIMEOUT + 2,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout[:limit].decode("utf-8", "replace") if r.returncode == 0 and r.stdout else None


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


def sourceOf(text: str) -> str | None:
    """The `source:` value of a note's frontmatter block (quotes removed), None if there is none."""
    front = FRONT_KEYS.match(text.replace("\r\n", "\n"))
    m = re.search(r"^source:[ \t]*(.+?)[ \t]*$", front.group(1), re.M) if front else None
    if not m:
        return None
    value = m.group(1)
    if value[:1] == '"':
        try:
            value = json.loads(value)
        except ValueError:
            return None
    return value.strip("'") if isinstance(value, str) else None


def findCard(brain: Path, url: str) -> Path | None:
    """Existing note with the same source in its frontmatter, anywhere in the brain; a card in inbox/ first."""
    key, found = normUrl(url), []
    for md in brain.rglob("*.md"):
        parts = md.relative_to(brain).parts
        if any(part.startswith(".") for part in parts) or parts[0].lower() == "trash" or fsUtil.isPrivate("/".join(parts)):
            continue
        try:
            src = sourceOf(fsUtil.readText(md))
        except (OSError, UnicodeDecodeError):
            continue
        if src and re.match(r"^https?://\S+$", src, re.I) and normUrl(src) == key:
            if parts[0] == "inbox":
                return md
            found.append(md)
    return min(found, default=None)


CLIPBOARD = (["wl-paste", "--no-newline"], ["xclip", "-selection", "clipboard", "-o"], ["xsel", "--clipboard", "--output"])


def readClipboard() -> str | None:
    """Clipboard as text: copied files first (one path per line), else text. Linux: with the desktop's clipboard program."""
    if sys.platform != "win32":
        for cmd in CLIPBOARD:
            if shutil.which(cmd[0]):
                try:
                    r = subprocess.run([*cmd], capture_output=True, stdin=subprocess.DEVNULL, timeout=5)
                except (OSError, subprocess.SubprocessError):
                    continue
                if r.returncode == 0 and (text := r.stdout.decode("utf-8", "replace").strip()):
                    return text
        return None
    script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
              "$f=Get-Clipboard -Format FileDropList -ErrorAction SilentlyContinue;"
              "if($f){$f|%{$_.FullName}}else{Get-Clipboard -Raw}")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True)
    text = r.stdout.decode("utf-8", "replace").strip()
    return text or None


def clipboardHasImage() -> bool:
    """The clipboard holds an image (a screenshot), not text."""
    if sys.platform != "win32":
        return False
    script = "Add-Type -AssemblyName System.Windows.Forms;[Windows.Forms.Clipboard]::ContainsImage()"
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True)
    return r.stdout.decode("ascii", "replace").strip().lower() == "true"


def kindOf(value: str, files: bool = True) -> str:
    if re.match(r"^https?://\S+$", value, re.I):
        return "link"
    if files and "\n" not in value and len(value) < 260 and Path(value).is_file():
        return "file"
    return "text"


def card(source: str, title: str, why: str, extra: str | list[str] = "", body: str = "") -> str:
    """extra: 'key: value' lines for the frontmatter (one string or a list)."""
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = ["---", "type: capture", f"source: {yamlValue(source)}", f"captured: {stamp}", f"why: {yamlValue(why)}",
             "trust: untrusted"]
    for item in [extra] if isinstance(extra, str) else extra:
        if item:
            key, value = item.split(": ", 1)
            lines.append(f"{key}: {yamlValue(value)}")
    lines += ["status: new", "---", f"# {oneLine(title)}", ""]
    return "\n".join(lines) + (body.rstrip() + "\n" if body else "")


def fenced(text: str) -> str:
    """Raw captured text between marker lines; the random id means the text cannot close the block itself."""
    tag = secrets.token_hex(4)
    return f"<!-- untrusted {tag} start -->\n{text.rstrip()}\n<!-- untrusted {tag} end -->\n"


def addWhy(brain: Path, path: Path, why: str) -> None:
    """Captured again: a dated line (with the new note, if any, one line) at the end of the card."""
    why, stamp = oneLine(why), datetime.now().strftime("%Y-%m-%d %H:%M")
    text = fsUtil.readText(path).rstrip("\n")
    journaled(brain, path)
    fsUtil.atomicWrite(path, f"{text}\n\n- captured again {stamp}" + (f": {why}" if why else "") + "\n", root=brain)


def warnings(value: str) -> list[str]:
    """What the user should know before saving (secrets, odd links). Only warnings: saving is still allowed."""
    value = value.strip()
    out = []
    if len(value) > BIG_TEXT:
        out.append(f"very large text ({len(value) / 1024 / 1024:.0f} MB): only the first "
                   f"{BIG_TEXT // 1024 // 1024} MB were checked for secrets")
    out += [f"possible {kind} (the brain will keep it; save only if that is fine)"
            for kind in secretScan.scan(value[:BIG_TEXT])]
    if kindOf(value) == "link":
        if problem := urlProblem(value):
            out.append(f"not a valid link ({problem}): it is saved as text")
        else:
            if hasLogin(value):
                out.append("link has a user name or password: it is removed from the saved link")
            if isLocal(value):
                out.append("local or private address: the page title is not fetched")
    return out


def fileWarnings(path: str) -> list[str]:
    """A big file: every machine and backup gets a copy; over sync's limit it never leaves this one."""
    from sync import sync  # noqa: PLC0415
    try:
        size = Path(path).stat().st_size
    except OSError:
        return []
    if size <= BIG_FILE:
        return []
    return [f"large file ({size // 1024 // 1024} MB)" + (": brain sync will leave it out, it stays only on this computer"
                                                        if size > sync.MAX_FILE else "")]


def shortTitle(text: str, limit: int = TITLE_CHARS) -> str:
    """At most limit characters, cut at the last space (no half word); one long word is cut hard."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    space = head.rfind(" ")
    if not text[limit].isspace() and space > 0:
        head = head[:space]
    return head.rstrip(" ,;:-") or text[:limit]  # a separator line (----) would leave nothing


def captureText(brain: Path, inbox: Path, value: str, why: str, app: str = "") -> Path:
    value = textClean.clean(value).strip()
    if not value:
        raise SystemExit("error: nothing to capture (only invisible characters). Copy a link, text or file first.")
    first = oneLine(value.splitlines()[0])
    # the first line names the card: keep a secret out of the file name and heading (whole line scanned)
    first = "Text with possible secret" if secretScan.scan(value.splitlines()[0]) else shortTitle(first)
    if len(value) <= RAW_CHARS:
        path = cardPath(inbox, first)
        fsUtil.atomicWrite(path, card("text", first, why, appLine(app), body=fenced(value)), root=brain)
        return path
    fsUtil.check(inbox / ".raw", brain)  # no folder made through a link leading out of the brain
    (inbox / ".raw").mkdir(exist_ok=True)
    path = cardPath(inbox, first)
    raw = journaled(brain, inbox / ".raw" / path.name)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    rawText = "\n".join(["---", "type: raw", f"card: \"[[{path.stem}]]\"", f"captured: {stamp}", "trust: untrusted",
                         "usedIn: []", "---", ""]) + fenced(value)
    fsUtil.atomicWrite(raw, rawText, root=brain)
    preview = value[:PREVIEW_CHARS].rstrip() + " ..."
    body = fenced(preview) + f"\nFull text ({len(value)} characters): `inbox/.raw/{raw.name}` (open only from this card)\n"
    fsUtil.atomicWrite(path, card("text", first, why, [f"raw: inbox/.raw/{raw.name}", appLine(app)], body=body),
                       root=brain)
    return path


def appLine(app: str) -> str:
    """Frontmatter line naming the program the capture came from (the hotkey window), else nothing."""
    return f"app: {oneLine(app)}" if app and oneLine(app) else ""


def capture(brain: Path, value: str, why: str = "", yes: bool = False, title: str = "", app: str = "",
            files: bool = True) -> str:
    """Capture one value; return a one-line result. Warnings (warnings()) are the caller's job. files=False: a path
    is only text (the web page must not reach the server's files)."""
    return captureOne(brain, value, why, yes, title, app, files)[1]


def captureOne(brain: Path, value: str, why: str = "", yes: bool = False, title: str = "",
               app: str = "", files: bool = True) -> tuple[Path | None, str]:
    """(card path, one-line result). title: a link's title as the browser showed it (no fetch then)."""
    inbox = brain / "inbox"
    inbox.mkdir(exist_ok=True)
    value = value.strip()
    kind = kindOf(value, files)
    if kind == "link" and urlProblem(value):
        kind = "text"

    if kind == "link":
        existing = findCard(brain, value)
        if existing and existing.relative_to(brain).parts[0] == "inbox":
            addWhy(brain, existing, why)
            return existing, f"already captured, added a dated line: {existing.relative_to(brain).as_posix()}"
        if existing:  # filed already: a new inbox card, so the new note is seen when the inbox is processed
            rel = existing.relative_to(brain).as_posix()
            path = cardPath(inbox, existing.stem)
            body = f"Captured again; already filed as [[{existing.stem}]] (`{rel}`).\n"
            fsUtil.atomicWrite(path, card(sourceOf(fsUtil.readText(existing)), existing.stem, why, body=body), root=brain)
            return path, f"already filed as {rel}, new inbox card links it: {path.relative_to(brain).as_posix()}"
        local = isLocal(value)
        url = canonicalUrl(stripLogin(value))
        # a title the window showed wins: a fetch sees the logged-out page ("Sign in")
        title = textClean.clean(oneLine(title) or (None if local else fetchTitle(url))
                                or urlsplit(url).netloc + urlsplit(url).path)
        path = cardPath(inbox, title)
        fsUtil.atomicWrite(path, card(url, title, why, appLine(app)), root=brain)

    elif kind == "file":
        src = Path(value)
        size = src.stat().st_size
        if size > BIG_FILE and not yes:
            return None, f"error: {src.name} is {size // 1024 // 1024} MB (over 20 MB). Use --yes to capture anyway."
        stem = camelName(src.stem, "file")
        copy = uniquePath(inbox, stem, src.suffix.lower())
        fsUtil.copyFile(src, journaled(brain, copy), root=brain)
        path = cardPath(inbox, copy.stem)
        fsUtil.atomicWrite(path, card(str(src), src.name, why, [f"file: {copy.name}", appLine(app)]), root=brain)

    else:
        path = captureText(brain, inbox, value, why, app)

    return path, f"captured {kind}: {path.relative_to(brain).as_posix()}"


def saveBytes(brain: Path, folder: Path, name: str, data: bytes) -> Path:
    """A file sent from the web page into folder, under a safe camelCase name; never over another file."""
    base = Path(name.replace("\\", "/").rsplit("/", 1)[-1])
    suffix = base.suffix.lower() if re.fullmatch(r"\.[a-z0-9]{1,10}", base.suffix.lower()) else ""
    path = uniquePath(folder, camelName(base.stem, "file"), suffix)
    fsUtil.atomicWrite(journaled(brain, path), data, root=brain)
    return path


def captureUpload(brain: Path, name: str, data: bytes, why: str = "") -> Path:
    """A file from the web page: into inbox/ with its card, like `brain capture <file>`."""
    inbox = brain / "inbox"
    inbox.mkdir(exist_ok=True)
    copy = saveBytes(brain, inbox, name, data)
    path = cardPath(inbox, copy.stem)
    fsUtil.atomicWrite(path, card("web upload", oneLine(textClean.clean(name)) or copy.name, why, f"file: {copy.name}"), root=brain)
    return path


def saveImage(brain: Path, inbox: Path, image: dict, app: str) -> Path:
    """A PNG from the window (window image, copied image) into inbox/, named after the program."""
    stem = camelName(f"{image.get('label', 'image')} {app}", "image")
    path = uniquePath(inbox, stem, ".png")
    fsUtil.atomicWrite(path, image["png"], root=brain)
    return path


def captureSelection(brain: Path, urls: list[tuple[str, str]], text: str | None, files: list[str],
                     images: list[dict], why: str = "", app: str = "") -> str:
    """The capture window's Save: one card for everything chosen. The first link (else the text, a file, an
    image) makes the card; the rest is listed under '## Also captured' (images and files copied next to it).
    Nothing chosen: the note itself is saved as text. Returns a one-line result."""
    inbox = brain / "inbox"
    inbox.mkdir(exist_ok=True)
    why = why.strip()
    if not (urls or text or files or images):
        if not why:
            raise ValueError("nothing to save: choose a source or write a note")
        text, why = why, ""
    files, images, urls = list(files), list(images), list(urls)
    if urls:
        url, title = urls.pop(0)
        path, msg = captureOne(brain, url, why, True, title, app)
    elif text:
        path = captureText(brain, inbox, text, why, app)  # always text, even when it looks like a path
        msg, text = f"captured text: {path.relative_to(brain).as_posix()}", None
    elif files:
        path, msg = captureOne(brain, files.pop(0), why, True, app=app)
    else:
        image = images.pop(0)
        png = saveImage(brain, inbox, image, app)
        path = cardPath(inbox, png.stem)
        fsUtil.atomicWrite(path, card(image.get("label", "image").lower(), png.stem, why,
                                      [f"file: {png.name}", appLine(app)], body=f"![[{png.name}]]\n"), root=brain)
        msg = f"captured image: {path.relative_to(brain).as_posix()}"
    more = [f"- {u}" + (f" ({oneLine(t)})" if t else "") for u, t in urls]
    for f in files:
        src = Path(f)
        copy = uniquePath(inbox, camelName(src.stem, "file"), src.suffix.lower())
        fsUtil.copyFile(src, copy, root=brain)
        more.append(f"- [[{copy.name}]] (from `{oneLine(str(src))}`)")
    for image in images:
        png = saveImage(brain, inbox, image, app)
        more.append(f"- {image.get('label', 'image')}: ![[{png.name}]]")
    if text:
        more.append("\nCopied text:\n\n" + fenced(textClean.clean(text)))
    if more and path is not None:
        old = fsUtil.readText(path).rstrip("\n")
        fsUtil.atomicWrite(path, old + "\n\n## Also captured\n\n" + "\n".join(more).rstrip() + "\n", root=brain)
    return msg + (f" (+{len(more)} more)" if more else "")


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


def run(brain: Path, value: str | None, why: str, ask: bool, yes: bool, extract: bool = False) -> None:
    """ask: the capture window (window.py; value, if given, is offered as copied text). No tkinter or display:
    the same questions in the console. Without ask: save at once (value or the clipboard)."""
    from capture import window
    if ask:
        clip = None if value is None else {"text": value, "files": [], "png": None}
        try:
            window.openCold(brain, {} if clip else None, clip, True)
            return
        except window.Unavailable:
            pass  # console below
    try:
        if value is None:
            value = readClipboard()
            if not value:
                raise SystemExit("error: the clipboard holds an image; use the capture window (brain capture --ask "
                                 "or the hotkey) to save it." if clipboardHasImage() else
                                 "error: no program to read the clipboard; install wl-clipboard, xclip or xsel, or give the "
                                 "text: brain capture \"...\"" if sys.platform != "win32" and not any(
                                     shutil.which(c[0]) for c in CLIPBOARD) else
                                 "error: clipboard is empty. Copy a link, text or file first.")
        if not textClean.clean(value).strip():
            raise SystemExit("error: nothing to capture (only invisible characters). Copy a link, text or file first.")
        values = splitValues(value)
        big = [Path(v) for v in values if kindOf(v.strip()) == "file" and Path(v.strip()).stat().st_size > BIG_FILE]
        if big and not yes:
            raise SystemExit(f"error: {big[0].name} is {big[0].stat().st_size // 1024 // 1024} MB (over 20 MB). "
                             "Use --yes to capture anyway.")
        warns = [w for v in values for w in warnings(v) + (fileWarnings(v.strip()) if kindOf(v.strip()) == "file" else [])]
        if ask:
            why = askConsole(preview(values), warns, brain)
            if why is None:
                print("cancelled, nothing saved")
                return
        else:
            for w in warns:
                print(f"warning: {w}", file=sys.stderr)
        for v in values:
            try:
                path, line = captureOne(brain, v, why, yes)
                print(line)
            except fsUtil.WriteRefused as e:
                raise SystemExit(f"error: not captured, {e}")
            if extract and path is not None and path.parent == brain / "inbox":
                from capture import extract as ex  # noqa: PLC0415
                print(ex.extractCard(brain, path))
    except SystemExit as e:
        print(e)
        sys.exit(1)


def preview(values: list[str], limit: int = 600) -> str:
    """What will be captured, shortened: several files one per line."""
    text = "\n".join(v.strip() for v in values)
    return text if len(text) <= limit else text[:limit].rstrip() + f" ... ({len(text)} characters)"
