"""Pull the text out of a capture: YouTube subtitles, audio/video speech, PDF, DOCX, web articles (`brain extract`).

  brain extract <card>... | --all [--force]   for inbox cards; `brain capture <x> --extract` does it at capture
  brain extras                                which helper programs are installed, and how to install the rest

Every helper is optional: when one is missing the card is left as it is and the message names what to install.
  YouTube link    yt-dlp (metadata + subtitles: the video's own, else automatic; original language first, then
                  English), timestamps every ~30 s; no subtitles and whisper is there: the audio is transcribed
  audio / video   whisper (openai-whisper, needs ffmpeg): speech to text, language detected
  PDF             pdftotext (poppler)
  DOCX            standard library (the document's XML)
  other link      defuddle (if the `defuddle` command is installed: main content as Markdown), else the standard
                  library: the page's <article>, else <main>, else <body>, without scripts, menus, headers, footers
Output: inbox/.raw/<card name>.md (frontmatter type raw, card, captured, extracted, trust untrusted, usedIn: [];
the text between untrusted marker lines, invisible characters removed); the card gets `raw:` and `extracted:` lines
and a short preview. The agent summarizes it only when the user asks ("process the inbox"); nothing runs on its own.
Never installs anything (npx would download defuddle: not used).
"""

import html
import io
import json
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

from capture import capture as cap
from core import fsUtil
from safety import textClean

TIMEOUT = 120
WHISPER_TIMEOUT = 3 * 3600
PREVIEW = 400
MEDIA = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".mp4", ".mkv", ".webm", ".mov", ".avi"}
NOWINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
TOOLS = {  # command: (what it does here, how to install)
    "yt-dlp": ("YouTube subtitles and video info", "pip install yt-dlp"),
    "whisper": ("speech to text for audio, video and YouTube without subtitles", "pip install openai-whisper (+ ffmpeg)"),
    "ffmpeg": ("needed by whisper", "winget install Gyan.FFmpeg  /  apt install ffmpeg"),
    "pdftotext": ("PDF text", "poppler: winget install oschwartz10612.Poppler  /  apt install poppler-utils"),
    "defuddle": ("cleaner web articles (optional; without it the standard library is used)", "npm install -g defuddle"),
}


class Missing(Exception):
    """A helper program is not installed."""


def which(name: str) -> str | None:
    return shutil.which(name)


def runTool(args: list[str], timeout: int = TIMEOUT) -> str:
    r = subprocess.run([*args], capture_output=True, timeout=timeout, creationflags=NOWINDOW)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError((err[-1] if err else f"exit {r.returncode}")[:300])
    return r.stdout.decode("utf-8", "replace")


# ---- web pages ----

class Article(HTMLParser):
    """Page text as light Markdown: the <article> (else <main> / role=main, else <body>) without scripts, menus,
    headers, footers, forms; headings as #, list items as -, table cells apart."""
    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "button", "iframe",
            "template", "select", "head"}
    SKIP_ROLES = {"navigation", "banner", "contentinfo", "search", "complementary"}
    BLOCK = {"p", "div", "section", "article", "main", "tr", "table", "ul", "ol", "pre", "blockquote",
             "figure", "figcaption", "dd", "dt", "body"}
    VOID = {"br", "img", "hr", "input", "meta", "link", "source", "wbr", "area", "col", "embed", "param", "track"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: dict[str, list[str]] = {"article": [], "main": [], "body": []}
        self.inside = {"article": 0, "main": 0}
        self.skip = 0
        self.stack: list[tuple[str, str | None, bool]] = []

    def emit(self, text: str) -> None:
        self.parts["body"].append(text)
        for k, depth in self.inside.items():
            if depth:
                self.parts[k].append(text)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in self.VOID:
            if tag == "br" and not self.skip:
                self.emit("\n")
            return
        role = (a.get("role") or "").lower()
        skipped = tag in self.SKIP or role in self.SKIP_ROLES
        key = "article" if tag == "article" else "main" if tag == "main" or role == "main" else None
        self.stack.append((tag, key, skipped))
        self.skip += skipped
        if key:
            self.inside[key] += 1
        if self.skip:
            return
        if re.fullmatch(r"h[1-6]", tag):
            self.emit("\n\n" + "#" * int(tag[1]) + " ")
        elif tag == "li":
            self.emit("\n- ")
        elif tag in ("td", "th"):
            self.emit(" | " if tag == "td" else "\n")
        elif tag in self.BLOCK:
            self.emit("\n\n")

    def handle_endtag(self, tag):
        if tag in self.VOID or not any(s[0] == tag for s in self.stack):
            return
        while self.stack:  # close up to the matching tag (HTML often leaves tags open)
            name, key, skipped = self.stack.pop()
            self.skip -= skipped
            if key:
                self.inside[key] -= 1
            if name == tag:
                break
        if not self.skip and (tag in self.BLOCK or re.fullmatch(r"h[1-6]", tag)):
            self.emit("\n\n")

    def handle_data(self, data):
        if not self.skip and data:
            self.emit(re.sub(r"\s+", " ", data))  # a lone space between two tags still parts two words

    def text(self) -> str:
        for k in ("article", "main", "body"):
            t = tidy("".join(self.parts[k]))
            if len(t) > 200 or k == "body":
                return t
        return ""


def tidy(text: str) -> str:
    lines = [re.sub(r" {2,}", " ", line).strip() for line in text.splitlines()]
    lines = ["" if not line.strip(" |") else line for line in lines]  # empty table rows
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return re.sub(r"^#+ *$", "", out, flags=re.M)


def webPage(url: str) -> tuple[str, str]:
    if which("defuddle"):
        try:
            text = runTool([which("defuddle"), "parse", url, "--markdown"])
            if len(text.strip()) > 200:
                return text.strip(), "defuddle"
        except (RuntimeError, OSError, subprocess.SubprocessError):
            pass
    page = cap._get(url, limit=3_000_000)
    if not page:
        raise RuntimeError("the page could not be read (login, paywall or offline?)")
    parser = Article()
    parser.feed(page)
    text = parser.text()
    if len(text) < 80:
        raise RuntimeError("no readable text on the page (built by JavaScript?)")
    return text, "html"


# ---- YouTube ----

def vttText(vtt: str) -> str:
    """Subtitle text: cue timings dropped, tags removed, the repeated lines of automatic captions said once, a
    [mm:ss] mark about every 30 seconds."""
    out, last, mark = [], "", -30.0
    when = 0.0
    for line in vtt.splitlines():
        m = re.match(r"(?:(\d+):)?(\d+):(\d+)[.,]\d+\s+-->", line)
        if m:
            when = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            continue
        if not line.strip() or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or line.strip().isdigit():
            continue
        text = html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
        if not text or text == last:
            continue
        last = text
        if when - mark >= 30:
            mark = when
            out.append(f"\n[{int(when // 60):02d}:{int(when % 60):02d}] ")
        out.append(text + " ")
    return re.sub(r"[ \t]+\n", "\n", "".join(out)).strip()


def pickTrack(info: dict) -> tuple[str, str] | None:
    """(url, label) of the best vtt subtitle track."""
    lang = (info.get("language") or "en").split("-")[0]
    order = [(info.get("subtitles") or {}, [lang, "en"], "subtitles"),
             (info.get("automatic_captions") or {}, [f"{lang}-orig", lang, "en-orig", "en"], "automatic captions")]
    for tracks, langs, label in order:
        for want in langs:
            for key, formats in tracks.items():
                if key == want or key.startswith(want + "-") and label == "subtitles":
                    for f in formats or []:
                        if f.get("ext") == "vtt" and f.get("url"):
                            return f["url"], f"{label} ({key})"
    return None


def youtube(url: str) -> tuple[str, str]:
    exe = which("yt-dlp")
    if not exe:
        raise Missing("yt-dlp (pip install yt-dlp)")
    info = json.loads(runTool([exe, "-J", "--skip-download", "--no-warnings", "--no-playlist", url]))
    head = [f"Title: {info.get('title', '')}", f"Channel: {info.get('uploader') or info.get('channel') or ''}"]
    if info.get("duration"):
        head.append(f"Length: {int(info['duration']) // 60} min")
    if info.get("upload_date"):
        d = info["upload_date"]
        head.append(f"Published: {d[:4]}-{d[4:6]}-{d[6:]}")
    chapters = info.get("chapters") or []
    if chapters:
        head.append("Chapters: " + "; ".join(f"{int(c.get('start_time', 0)) // 60:02d}:{int(c.get('start_time', 0)) % 60:02d} "
                                             f"{c.get('title', '')}" for c in chapters[:40]))
    desc = (info.get("description") or "").strip()
    track = pickTrack(info)
    if track:
        vtt = cap._get(track[0], limit=20_000_000)
        if vtt:
            body = vttText(vtt)
            return "\n".join(head) + "\n\n## Description\n\n" + desc + "\n\n## Transcript\n\n" + body, "yt-dlp " + track[1]
    if which("whisper") and which("ffmpeg"):
        with tempfile.TemporaryDirectory() as tmp:
            runTool([exe, "-x", "--audio-format", "mp3", "--no-playlist", "-o", str(Path(tmp) / "audio.%(ext)s"), url],
                    timeout=1800)
            spoken = whisper(Path(tmp) / "audio.mp3")
        return "\n".join(head) + "\n\n## Description\n\n" + desc + "\n\n## Transcript\n\n" + spoken, "yt-dlp + whisper"
    note = "\n\n(no subtitles; install whisper and ffmpeg for a transcript)"
    return "\n".join(head) + "\n\n## Description\n\n" + desc + note, "yt-dlp info only"


# ---- files ----

def whisper(path: Path) -> str:
    exe = which("whisper")
    if not exe or not which("ffmpeg"):
        raise Missing("whisper and ffmpeg (pip install openai-whisper; ffmpeg)")
    with tempfile.TemporaryDirectory() as tmp:
        runTool([exe, str(path), "--model", "base", "--output_format", "txt", "--output_dir", tmp, "--fp16", "False"],
                timeout=WHISPER_TIMEOUT)
        out = list(Path(tmp).glob("*.txt"))
        return out[0].read_text(encoding="utf-8", errors="replace").strip() if out else ""


def pdf(path: Path) -> str:
    exe = which("pdftotext")
    if not exe:
        raise Missing("pdftotext (poppler)")
    return runTool([exe, "-layout", "-enc", "UTF-8", str(path), "-"]).strip()


def docx(path: Path) -> str:
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    with zipfile.ZipFile(path) as z:
        root = ElementTree.parse(io.BytesIO(z.read("word/document.xml"))).getroot()
    paras = []
    for p in root.iter(ns + "p"):
        style = p.find(f"{ns}pPr/{ns}pStyle")
        text = "".join(t.text or "" for t in p.iter(ns + "t"))
        if not text.strip():
            continue
        level = re.match(r"Heading(\d)", style.get(ns + "val", "")) if style is not None else None
        paras.append(("#" * int(level.group(1)) + " " if level else "") + text)
    return "\n\n".join(paras)


# ---- cards ----

def front(text: str) -> dict:
    m = cap.FRONT_KEYS.match(text.replace("\r\n", "\n"))
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        key, _, value = line.partition(":")
        value = value.strip()
        if value[:1] == '"':
            try:
                value = json.loads(value)
            except ValueError:
                pass
        out[key.strip()] = value
    return out


def kindOf(brain: Path, card: Path, meta: dict) -> tuple[str, str]:
    """(kind, target): youtube/web with the url, pdf/docx/media with the file path."""
    if meta.get("file"):
        f = card.parent / meta["file"]
        ext = f.suffix.lower()
        kind = "pdf" if ext == ".pdf" else "docx" if ext == ".docx" else "media" if ext in MEDIA else "file"
        return kind, str(f)
    src = meta.get("source", "")
    if re.match(r"^https?://", src or "", re.I):
        return ("youtube" if cap.youtubeId(src) else "web"), src
    return "text", ""


def extractCard(brain: Path, card: Path, force: bool = False) -> str:
    """Extract one card's content into inbox/.raw/; returns a one-line result."""
    rel = card.relative_to(brain).as_posix()
    text = fsUtil.readText(card)
    meta = front(text)
    if meta.get("type") != "capture":
        return f"{rel}: not a capture card"
    if meta.get("raw") and not force:
        return f"{rel}: has its text already ({meta['raw']})"
    kind, target = kindOf(brain, card, meta)
    try:
        if kind == "youtube":
            body, how = youtube(target)
        elif kind == "web":
            if cap.isLocal(target):
                return f"{rel}: local address, not fetched"
            body, how = webPage(target)
        elif kind == "pdf":
            body, how = pdf(Path(target)), "pdftotext"
        elif kind == "docx":
            body, how = docx(Path(target)), "docx"
        elif kind == "media":
            body, how = whisper(Path(target)), "whisper"
        else:
            return f"{rel}: nothing to extract ({kind})"
    except Missing as e:
        return f"{rel}: needs {e}; see brain extras"
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile,
            ElementTree.ParseError) as e:
        return f"{rel}: could not extract ({e})"
    body = textClean.clean(body).strip()
    if not body:
        return f"{rel}: no text found"
    return f"{rel}: {len(body)} characters ({how}) -> {write(brain, card, text, body, how)}"


def write(brain: Path, card: Path, text: str, body: str, how: str) -> str:
    """The text into inbox/.raw/ (also for a card that was filed already), a private card's next to it; returns where."""
    folder = card.parent if fsUtil.isPrivate(card.relative_to(brain).as_posix()) else brain / "inbox"
    raw = folder / ".raw" / card.name
    rel = raw.relative_to(brain).as_posix()
    fsUtil.check(raw.parent, brain)
    raw.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    rawText = "\n".join(["---", "type: raw", f"card: \"[[{card.stem}]]\"", f"captured: {stamp}",
                         f"extracted: {cap.yamlValue(how)}", "trust: untrusted", "usedIn: []", "---", ""]) + cap.fenced(body)
    fsUtil.atomicWrite(raw, rawText, root=brain)
    lines = text.replace("\r\n", "\n").split("\n")
    end = lines.index("---", 1) if lines and lines[0] == "---" and "---" in lines[1:] else -1
    if end > 0:
        keep = [line for line in lines[1:end] if not line.startswith(("raw:", "extracted:"))]
        lines = ["---", *keep, f"raw: {rel}", f"extracted: {cap.yamlValue(how)}", "---", *lines[end + 1:]]
    preview = body[:PREVIEW].rstrip() + (" ..." if len(body) > PREVIEW else "")
    new = "\n".join(lines).rstrip("\n") + "\n\n" + cap.fenced(preview) + \
        f"\nFull text ({len(body)} characters, {how}): `{rel}` (open only from this card)\n"
    fsUtil.atomicWrite(card, new, root=brain)
    return rel


def run(brain: Path, cards: list[str], everything: bool, force: bool) -> int:
    inbox = brain / "inbox"
    if everything:
        targets = sorted(p for p in inbox.glob("*.md"))
    else:
        targets = []
        for c in cards:
            p = Path(c)
            p = p if p.is_absolute() else ((Path.cwd() / p) if (Path.cwd() / p).exists() else brain / c)
            targets.append(p.resolve())
    if not targets:
        print("no cards (give card paths or --all)")
        return 1
    for p in targets:
        if not p.is_file() or brain.resolve() not in p.parents:
            print(f"{p}: not a card in the brain")
            continue
        meta = front(fsUtil.readText(p))
        if everything and (meta.get("type") != "capture" or meta.get("raw") and not force):
            continue
        print(extractCard(brain, p, force))
    return 0


def extras() -> int:
    print("Helpers for brain extract (all optional; nothing is installed for you):")
    for name, (what, how) in TOOLS.items():
        where = which(name)
        print(f"  {'ok     ' if where else 'missing'}  {name:<10} {what}" + ("" if where else f"\n             install: {how}"))
    print("Without them: DOCX and web pages still work (standard library).")
    return 0

