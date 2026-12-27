"""What the capture window offers (sources) and which start selected: pure logic, tested without a window.

A source is a dict: kind (url, text, file, image), key (Alt+key toggles it), label, value, title, on, clipboard
(it came from the clipboard), image ({png, width, height, method}), pending (still being read), warns (secrets,
odd links). Rules:
- The tab in front (Chromium browsers) starts selected; it is read in the background (pending until then).
- The clipboard starts selected only when it changed since the last capture and not longer than CLIP_FRESH ago (fresh);
  else it is offered, off: an old screenshot must not slip into a card.
- The window picture is offered, always off (whatever is in front may be private).
- A copied link equal to the tab link is one source.
"""

import json
import re
from pathlib import Path

from capture import capture as cap

KEYS = {"page": "s", "link": "l", "text": "t", "image": "i", "window": "w"}
CLIP_FRESH = 5 * 60  # seconds
STATE = "capture.json"  # in the data folder: the clipboard number of the last capture (losable, K6)


def lastClipboard(dataDir: Path) -> int | None:
    try:
        return json.loads((dataDir / STATE).read_text(encoding="utf-8")).get("usedClipboard")
    except (OSError, ValueError, AttributeError):
        return None


def rememberClipboard(dataDir: Path, sequence: int | None) -> None:
    if sequence is None:
        return
    try:
        dataDir.mkdir(parents=True, exist_ok=True)
        (dataDir / STATE).write_text(json.dumps({"usedClipboard": sequence}), encoding="utf-8")
    except OSError:
        pass


def isFresh(sequence: int | None, last: int | None, copied: tuple | None, now: float) -> bool:
    """The clipboard with this number starts selected. last: the number of the last capture; copied: (number, time) of the
    last copy the listener saw, None when nobody watched (then its age does not count)."""
    if sequence is not None and sequence == last:
        return False
    return copied is None or copied[0] != sequence or now - copied[1] <= CLIP_FRESH


def isLink(text: str) -> bool:
    return bool(re.match(r"^https?://\S+$", text.strip(), re.I)) and not cap.urlProblem(text.strip())


def sizeText(path: str) -> str:
    try:
        size = Path(path).stat().st_size
    except OSError:
        return ""
    return f"{size / 1024 / 1024:.1f} MB" if size >= 1024 * 1024 else f"{max(1, size // 1024)} KB"


def build(context: dict, clip: dict | None, fresh: bool, browser: bool = False, window: bool = False) -> list[dict]:
    """Sources in display order. context: {app, title}; clip: {text, files, png} or None; browser: the tab link
    is being read (pending source); window: a window picture is being taken (pending source)."""
    out = []

    def add(kind, key, label, value="", title="", on=False, clipboard=False, pending=False, image=None):
        warns = cap.warnings(value) if kind in ("url", "text") and value else cap.fileWarnings(value) if kind == "file" else []
        out.append(dict(kind=kind, key=key, label=label, value=value, title=title, on=on, clipboard=clipboard,
                        pending=pending, image=image, warns=warns))

    if browser:
        add("url", KEYS["page"], "Active tab", title=context.get("pageTitle", ""), on=True, pending=True)
    clip = clip or {}
    text = (clip.get("text") or "").strip()
    files = clip.get("files") or []
    if files:
        for n, f in enumerate(files[:9], 1):
            add("file", str(n), Path(f).name, f, sizeText(f), on=fresh and not cap.fileWarnings(f), clipboard=True)  # big: only when asked for
    elif text and isLink(text):
        add("url", KEYS["link"], "Copied link", text, on=fresh, clipboard=True)
    elif text and cap.textClean.clean(text).strip():
        add("text", KEYS["text"], "Copied text", text, on=fresh, clipboard=True)
    png = clip.get("png")
    if png:
        from capture import winApi
        info = winApi.pngInfo(png)
        if info:
            add("image", KEYS["image"], "Copied image", title=f"{info[0]}x{info[1]}", on=fresh, clipboard=True,
                image={"png": png, "width": info[0], "height": info[1], "method": "clipboard"})
    if window:
        add("image", KEYS["window"], "Window image", on=False, pending=True)
    return out


def resolve(sources: list[dict], key: str, value=None, title: str = "", image: dict | None = None) -> None:
    """A background read finished: fill the pending source, or drop it when nothing came (value None)."""
    for s in list(sources):
        if s["key"] != key or not s["pending"]:
            continue
        if value is None and image is None:
            sources.remove(s)
            return
        s["pending"] = False
        if image is not None:
            s["image"] = image
            s["title"] = f"{image['width']}x{image['height']} · {image['method']}"
        else:
            s["value"] = value
            s["title"] = title or s["title"]
            s["warns"] = cap.warnings(value)
            same = next((o for o in sources if o is not s and o["kind"] == "url" and o["value"]
                         and cap.normUrl(o["value"]) == cap.normUrl(value)), None)
            if same:  # the copied link is this tab: one source
                s["clipboard"] = True
                sources.remove(same)
        return


def toggle(sources: list[dict], key: str) -> bool:
    """Alt+key: switch the source on or off. False when no source has that key."""
    for s in sources:
        if s["key"] == key:
            s["on"] = not s["on"]
            return True
    return False


def reading(sources: list[dict]) -> bool:
    """A chosen source is still being read: Save waits for it."""
    return any(s["on"] and s["pending"] for s in sources)


def giveUp(sources: list[dict]) -> None:
    """Save goes on without the chosen sources that are still being read."""
    for s in sources:
        if s["on"] and s["pending"]:
            s["on"] = False


def chosen(sources: list[dict]) -> dict:
    """What Save writes: {urls: [(url, title)], text, files, images: [image + label]}, without what is still being read."""
    on = [s for s in sources if s["on"] and not s["pending"]]
    return {"urls": [(s["value"], s["title"]) for s in on if s["kind"] == "url"],
            "text": "\n\n".join(s["value"] for s in on if s["kind"] == "text") or None,
            "files": [s["value"] for s in on if s["kind"] == "file"],
            "images": [dict(s["image"], label=s["label"]) for s in on if s["kind"] == "image" and s["image"]]}


def warnings(sources: list[dict]) -> list[str]:
    return [w for s in sources if s["on"] for w in s["warns"]]


def usesClipboard(sources: list[dict]) -> bool:
    return any(s["on"] and s["clipboard"] for s in sources)
