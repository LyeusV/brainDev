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
warn (warnings()); the user decides. A copied file never gets a name an agent loads as instructions (AGENT_FILES),
and a file of the brain's private/ is not copied. Captures may run side by side: every new file is claimed (made
empty) before it is filled.
The AI reads and files it later ("process the inbox", brain-process-inbox skill).
"""

import html
import ipaddress
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import unicodedata
import urllib.parse
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

from capture import fetch
from core import fsUtil, lock, names
from safety import secretScan, textClean

MAX_NAME = 40
RAW_CHARS = 2000  # captured text longer than this goes to inbox/.raw/
PREVIEW_CHARS = 300
LINK_TITLE = 200
LINK_WAIT = 30  # seconds: many captures at once wait their turn
TRACKING = {"fbclid", "gclid", "dclid", "gbraid", "wbraid", "msclkid", "yclid", "igshid", "igsh", "si", "mc_cid",
            "mc_eid", "_hsenc", "_hsmi", "mkt_tok", "ref_src"}  # plus every utm_*
LOCAL_NAMES = ("localhost", ".localhost", ".local", ".lan", ".internal", ".home", ".corp", ".intranet")
LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
BIG_FILE = 20 * 1024 * 1024  # asked about before it is copied
PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".avif"}  # what the page shows (web/panels/files.py SHOWN)
PLAYED = PICTURES | {".mp4", ".m4v", ".mov", ".webm", ".3gp", ".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac"}  # its MEDIA: these too are shown in the card
BIG_TEXT = 5 * 1024 * 1024  # warnings() scans only this much of a huge clipboard text
AGENT_FILES = {"claude.md", "agents.md", "gemini.md", "skill.md"}  # agents load these as instructions
SCANNED_FILE = 1024 * 1024  # a copied text file up to this size is checked for secrets
LINE_SCANNED = 2000  # of the first line, for the title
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


def claimFile(brain: Path, folder: Path, stem: str, ext: str) -> Path:
    """A new empty folder/<stem><ext> (else <stem>2, 3 ...), a name no file in the brain has: a second image.png filed where the
    first one lies would take its place. Made at once, so two captures at the same moment never get the same name. A name an agent would load as instructions, or that a memory/ note has ([[rules]] must stay that
    one), gets "captured" in front."""
    if f"{stem}{ext}".lower() in AGENT_FILES or ext == ".md" and (brain / "memory" / f"{stem}.md").is_file():
        stem = "captured" + stem[0].upper() + stem[1:]
    path, n, there = folder / f"{stem}{ext}", 2, names.used(brain)
    fsUtil.check(path, brain)
    while True:
        try:
            if path.name.lower() not in there:
                path.touch(exist_ok=False)
                return journaled(brain, path, new=True)
        except FileExistsError:
            pass
        path, n = folder / f"{stem}{n}{ext}", n + 1


def fill(path: Path, write) -> Path:
    """write(path) for a claimed file; when it fails, the still empty claim goes again."""
    try:
        write(path)
    except BaseException:
        unclaim(path)
        raise
    return path


def unclaim(path: Path) -> None:
    """A claimed file whose write failed: removed while it is still empty."""
    if path.is_file() and not path.stat().st_size:
        path.unlink()


def fillText(brain: Path, path: Path, text: str) -> Path:
    return fill(path, lambda p: fsUtil.atomicWrite(p, text, root=brain))


def copyIn(brain: Path, folder: Path, src: Path) -> Path:
    """A copy of the file in folder under a camelCase name (the card keeps the original one)."""
    if isPrivateFile(brain, src):
        raise fsUtil.WriteRefused(f"{src.name} is in private/: it stays there")
    copy = fill(claimFile(brain, folder, camelName(src.stem, "file"), safeSuffix(src.name)),
                lambda p: fsUtil.copyFile(src, p, root=brain))
    os.chmod(copy, stat.S_IMODE(copy.stat().st_mode) | stat.S_IWRITE)  # a read-only source: the copy is a note
    return copy


def safeSuffix(name: str) -> str:
    suffix = Path(name).suffix.lower()
    return suffix if re.fullmatch(r"\.[a-z0-9_+~-]{1,16}", suffix) else ""


def isPrivateFile(brain: Path, src: Path) -> bool:
    try:
        return fsUtil.isPrivate(src.resolve().relative_to(brain.resolve()).as_posix())
    except (OSError, ValueError):
        return False  # outside the brain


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
    try:
        p = urlsplit(url)
    except ValueError:
        return None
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
    try:
        p = urlsplit(url)
    except ValueError:
        return "broken [address]"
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


def _get(url: str) -> str | None:
    return fetch.fetch(url)[0]


def fetchTitle(url: str) -> str | None:
    """The page's title; for a link to a file (PDF, picture ...) its name and what it is. None: not known."""
    vid = youtubeId(url)
    if vid:  # YouTube pages hide the title; its oEmbed endpoint gives it
        data = _get("https://www.youtube.com/oembed?format=json&url="
                    + urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}", safe=""))
        try:
            return str(json.loads(data)["title"]) if data else None
        except (ValueError, KeyError, TypeError):
            return None
    raw, fileType = fetch.fetch(url)
    if fileType:
        p = urlsplit(url)
        return f"{urllib.parse.unquote(p.path.rstrip('/').rsplit('/', 1)[-1]) or p.netloc} ({fileType})"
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
    for md in fsUtil.walkFiles(brain, {".git", ".brain"}):
        if md.suffix.lower() != ".md":
            continue
        parts = md.relative_to(brain).parts
        if any(part.startswith(".") for part in parts) or parts[0].lower() == "trash" or fsUtil.isPrivate("/".join(parts)):
            continue
        try:  # no single note, however broken, may stop a capture
            src = sourceOf(fsUtil.readText(md))
            if not src or not re.match(r"^https?://\S+$", src, re.I) or normUrl(src) != key:
                continue
        except Exception:
            continue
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
    r = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    text = r.stdout.decode("utf-8", "replace").strip()
    return text or None


def clipboardHasImage() -> bool:
    """The clipboard holds an image (a screenshot), not text."""
    if sys.platform != "win32":
        return False
    script = "Add-Type -AssemblyName System.Windows.Forms;[Windows.Forms.Clipboard]::ContainsImage()"
    r = subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", script], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.decode("ascii", "replace").strip().lower() == "true"


def isFile(value: str) -> bool:
    try:
        return "\n" not in value and len(value) < 4096 and Path(value).is_file()
    except (OSError, ValueError):  # a name too long for the system, a NUL
        return False


def unquoted(value: str) -> str:
    """'"C:\\a b.pdf"' (Explorer's "Copy as path") is that file."""
    value = value.strip()
    return value[1:-1] if len(value) > 2 and value[0] == value[-1] == '"' and isFile(value[1:-1]) else value


def kindOf(value: str, files: bool = True) -> str:
    if re.match(r"^https?://\S+$", value, re.I):
        return "link"
    if files and isFile(value):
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


def addWhy(brain: Path, path: Path, why: str, more: str = "") -> None:
    """Captured again: a dated line (with the new note, if any, one line) at the end of the card."""
    why, stamp = oneLine(why), datetime.now().strftime("%Y-%m-%d %H:%M")
    line = f"\n\n- captured again {stamp}" + (f": {why}" if why else "") + "\n" + (more and "\n" + more)
    fsUtil.rewrite(path, lambda text: text.rstrip("\n") + line, brain, before=lambda: journaled(brain, path))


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
    if size <= SCANNED_FILE:
        try:
            text = Path(path).read_bytes().decode("utf-8", "replace")
        except OSError:
            return []
        return [f"possible {kind} in {Path(path).name} (the copy goes into the brain; save only if that is fine)"
                for kind in secretScan.scan(text)]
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


def captureText(brain: Path, inbox: Path, value: str, why: str, app: str = "", more: str = "") -> Path:
    more = more and "\n" + more
    value = textClean.clean(value).strip()
    if not value:
        raise SystemExit("error: nothing to capture (only invisible characters). Copy a link, text or file first.")
    first = oneLine(value.splitlines()[0])
    # the first line names the card: keep a secret out of the file name and heading (more than the title is scanned)
    head = value.splitlines()[0][:LINE_SCANNED]
    first = "Text with possible secret" if secretScan.scan(head) else shortTitle(first)
    if len(value) <= RAW_CHARS:
        return fillText(brain, cardPath(inbox, first), card("text", first, why, appLine(app), body=fenced(value) + more))
    fsUtil.check(inbox / ".raw", brain)  # no folder made through a link leading out of the brain
    path = cardPath(inbox, first)
    try:
        raw, body = saveRaw(brain, inbox, path, value)
    except BaseException:
        unclaim(path)  # the card claimed above
        raise
    return fillText(brain, path, card("text", first, why, [f"raw: inbox/.raw/{raw.name}", appLine(app)], body=body + more))


def saveRaw(brain: Path, inbox: Path, card: Path, value: str) -> tuple[Path, str]:
    """A long text goes to inbox/.raw/<card's name>.md; (that file, what the card shows of it)."""
    folder = inbox / ".raw"
    fsUtil.check(folder, brain)
    folder.mkdir(exist_ok=True)
    raw, n = folder / card.name, 2
    while True:
        try:
            raw.touch(exist_ok=False)  # claimed at once: two captures of one link may run together
            break
        except FileExistsError:  # the same link captured again with another long text
            raw, n = folder / f"{card.stem}-{n}.md", n + 1
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    text = "\n".join(["---", "type: raw", f"card: \"[[{card.stem}]]\"", f"captured: {stamp}", "trust: untrusted",
                      "usedIn: []", "---", ""]) + fenced(value)
    fillText(brain, journaled(brain, raw, new=True), text)
    preview = value[:PREVIEW_CHARS].rstrip() + " ..."
    return raw, fenced(preview) + f"\nFull text ({len(value)} characters): `inbox/.raw/{raw.name}` (open only from this card)\n"


def appLine(app: str) -> str:
    """Frontmatter line naming the program the capture came from (the hotkey window), else nothing."""
    return f"app: {oneLine(app)}" if app and oneLine(app) else ""


def capture(brain: Path, value: str, why: str = "", yes: bool = False, title: str = "", app: str = "",
            files: bool = True) -> str:
    """Capture one value; return a one-line result. Warnings (warnings()) are the caller's job. files=False: a path
    is only text (the web page must not reach the server's files)."""
    return captureOne(brain, value, why, yes, title, app, files)[1]


def captureOne(brain: Path, value: str, why: str = "", yes: bool = False, title: str = "",
               app: str = "", files: bool = True, more: str = "") -> tuple[Path | None, str]:
    """(card path, one-line result). title: a link's title as the browser showed it (no fetch then). more: what a link's or a
    text's card says below it."""
    inbox = brain / "inbox"
    inbox.mkdir(exist_ok=True)
    value = unquoted(value) if files else value.strip()
    kind = kindOf(value, files)
    if kind == "link" and urlProblem(value):
        kind = "text"

    if kind == "link":
        with lock.held(brain, "captureLink", wait=LINK_WAIT):
            if done := captureAgain(brain, value, why, more):
                return done
        local = isLocal(value)
        url = canonicalUrl(stripLogin(value))
        # a title the window showed wins: a fetch sees the logged-out page ("Sign in")
        title = shortTitle(textClean.clean(oneLine(title) or (None if local else fetchTitle(url))
                                           or urlsplit(url).netloc + urlsplit(url).path), LINK_TITLE)
        with lock.held(brain, "captureLink", wait=LINK_WAIT):
            if done := captureAgain(brain, value, why, more):  # captured by another process while the title was fetched
                return done
            path = fillText(brain, cardPath(inbox, title), card(url, title, why, appLine(app), body=more))

    elif kind == "file":
        src = Path(value)
        size = src.stat().st_size
        if size > BIG_FILE and not yes:
            return None, f"error: {src.name} is {size // 1024 // 1024} MB (over 20 MB). Use --yes to capture anyway."
        copy = copyIn(brain, inbox, src)
        path = fillText(brain, cardPath(inbox, copy.stem),
                        card(str(src), src.name, why, [f"file: {copy.name}", appLine(app)]))

    else:
        path = captureText(brain, inbox, value, why, app, more)

    return path, f"captured {kind}: {path.relative_to(brain).as_posix()}"


def captureAgain(brain: Path, value: str, why: str, more: str = "") -> tuple[Path, str] | None:
    """The link is in the brain already: a dated line on its inbox card, or a new card that links the filed note.
    None when it is new, or when that note cannot be read or written (the capture must not be lost)."""
    existing = findCard(brain, value)
    if not existing:
        return None
    inbox, rel = brain / "inbox", existing.relative_to(brain).as_posix()
    try:
        if existing.relative_to(brain).parts[0] == "inbox":
            addWhy(brain, existing, why, more)
            return existing, f"already captured, added a dated line: {rel}"
        # filed already: a new inbox card, so the new note is seen when the inbox is processed
        source = sourceOf(fsUtil.readText(existing))
        body = f"Captured again; already filed as [[{existing.stem}]] (`{rel}`).\n" + (more and "\n" + more)
        path = fillText(brain, cardPath(inbox, existing.stem), card(source, existing.stem, why, body=body))
        return path, f"already filed as {rel}, new inbox card links it: {path.relative_to(brain).as_posix()}"
    except (OSError, UnicodeError, fsUtil.WriteRefused):
        return None


def claimName(brain: Path, folder: Path, name: str) -> Path:
    """claimFile() for a file sent from the web page, under a safe camelCase name."""
    base = Path(name.replace("\\", "/").rsplit("/", 1)[-1])
    return claimFile(brain, folder, camelName(base.stem, "file"), safeSuffix(base.name))


def saveBytes(brain: Path, folder: Path, name: str, data: bytes) -> Path:
    """A file sent from the web page into folder, under a safe camelCase name; never over another file."""
    return fill(claimName(brain, folder, name), lambda p: fsUtil.atomicWrite(p, data, root=brain))


def captureUpload(brain: Path, name: str, data: bytes, why: str = "") -> Path:
    """A file from the web page: into inbox/ with its card, like `brain capture <file>`."""
    inbox = brain / "inbox"
    inbox.mkdir(exist_ok=True)
    copy = saveBytes(brain, inbox, name, data)
    title = oneLine(textClean.clean(name)) or copy.name
    return fillText(brain, cardPath(inbox, copy.stem), card("web upload", title, why, f"file: {copy.name}",
                                                                f"![[{copy.name}]]\n" if copy.suffix.lower() in PLAYED else ""))


def captureSent(brain: Path, value: str, why: str, copies: list[tuple[Path, str]]) -> Path:
    """What the page sent together, as one card. copies: its files, in inbox/ already, with the names they had. The text (or link)
    makes the card, else the first file."""
    names_ = [(copy, oneLine(textClean.clean(name)).replace("`", "'") or copy.name) for copy, name in copies]
    line = lambda c, name: f"- {'!' * (c.suffix.lower() in PLAYED)}[[{c.name}]] (from `{name}`)"  # noqa: E731  (names.CARD_FILE)
    listed = lambda some: "## Also captured\n\n" + "\n".join(line(*x) for x in some) + "\n" if some else ""  # noqa: E731
    if textClean.clean(value).strip():
        return captureOne(brain, value.strip(), why, files=False, more=listed(names_))[0]
    first, name = names_[0]
    body = [f"![[{first.name}]]\n"] * (first.suffix.lower() in PLAYED) + [listed(names_[1:])]
    title = name + (f" (+{len(names_) - 1})" if names_[1:] else "")
    return fillText(brain, cardPath(brain / "inbox", first.stem), card("web upload", title, why, f"file: {first.name}", "\n".join(filter(None, body))))


def saveImage(brain: Path, inbox: Path, image: dict, app: str) -> Path:
    """A PNG from the window (window image, copied image) into inbox/, named after the program."""
    stem = camelName(f"{image.get('label', 'image')} {app}", "image")
    return fill(claimFile(brain, inbox, stem, ".png"), lambda p: fsUtil.atomicWrite(p, image["png"], root=brain))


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
    files, images, urls, more = list(files), list(images), list(urls), []
    if urls:
        url, title = urls.pop(0)
        path, msg = captureOne(brain, url, why, True, title, app)
    elif text:
        path = captureText(brain, inbox, text, why, app)  # always text, even when it looks like a path
        msg, text = f"captured text: {path.relative_to(brain).as_posix()}", None
    else:
        path = None
        while files and path is None:
            try:
                if not Path(src := files.pop(0)).exists():  # its path would be taken for a text
                    raise OSError("it is not there any more")
                path, msg = captureOne(brain, src, why, True, app=app)
            except (OSError, fsUtil.WriteRefused) as e:  # one that cannot be taken (in private/, open elsewhere) must not drop the others
                if not files and not images:
                    raise
                more.append(f"- not copied: `{oneLine(str(src))}` ({oneLine(str(e))})")
    if not urls and path is None and images:
        image = images.pop(0)
        png = saveImage(brain, inbox, image, app)
        path = fillText(brain, cardPath(inbox, png.stem), card(image.get("label", "image").lower(), png.stem, why,
                                                               [f"file: {png.name}", appLine(app)], body=f"![[{png.name}]]\n"))
        msg = f"captured image: {path.relative_to(brain).as_posix()}"
    more += [f"- {u}" + (f" ({oneLine(t)})" if t else "") for u, t in urls]
    for f in files:
        src = Path(f)
        try:
            copy = copyIn(brain, inbox, src)
        except (OSError, fsUtil.WriteRefused) as e:  # one file that cannot be read must not drop the others
            more.append(f"- not copied: `{oneLine(str(src))}` ({oneLine(str(e))})")
            continue
        more.append(f"- [[{copy.name}]] (from `{oneLine(str(src))}`)")
    for image in images:
        png = saveImage(brain, inbox, image, app)
        more.append(f"- {image.get('label', 'image')}: ![[{png.name}]]")
    if text:
        text = textClean.clean(text)
        more.append("\nCopied text:\n\n" + (fenced(text) if len(text) <= RAW_CHARS or path is None else saveRaw(brain, inbox, path, text)[1]))
    if more and path is not None:
        with lock.held(brain, "captureLink", wait=LINK_WAIT):  # another capture of the same link may write its line now
            fsUtil.rewrite(path, lambda old: old.rstrip("\n") + "\n\n## Also captured\n\n" + "\n".join(more).rstrip() + "\n", brain)
    return msg + (f" (+{len(more)} more)" if more else "")


def splitValues(value: str) -> list[str]:
    """Several copied files: one capture each; anything else: one capture."""
    lines = [v.strip() for v in value.splitlines() if v.strip()]
    return [unquoted(v) for v in lines] if lines and all(isFile(unquoted(v)) for v in lines) else [value]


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
        failed = []
        for v in values:  # one file that cannot be read must not stop the others
            try:
                print(captureOne(brain, v, why, yes)[1])
            except (fsUtil.WriteRefused, lock.Busy, OSError) as e:
                failed.append(f"error: not captured, {e}")
        if failed:
            raise SystemExit("\n".join(failed))
    except SystemExit as e:
        print(e)
        sys.exit(1)


def preview(values: list[str], limit: int = 600) -> str:
    """What will be captured, shortened: several files one per line."""
    text = "\n".join(v.strip() for v in values)
    return text if len(text) <= limit else text[:limit].rstrip() + f" ... ({len(text)} characters)"
