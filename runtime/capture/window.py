"""The capture window (tkinter): a note field, the sources to save (Alt+key toggles each), Enter saves, Esc closes,
Ctrl+F switches to Recall (search the brain, Enter opens the note).

Opened by the hotkey listener (listener.py: a warm, hidden Tk root, so the window shows at once) or by
`brain capture --ask` (cold). The tab link and the window picture are read in background threads and fill their
cards when ready. Look: LyeusV colors (the web's src/lib/colors.ts), light or dark as Windows apps are.
Drawing ideas: anti-aliased rounded shapes, source cards, key caps.
"""

import base64
import os
import queue
import re
import sys
import threading
import time
import webbrowser
from pathlib import Path

from capture import capture as cap
from capture import sources as src
from capture import winApi
from core import paths, settings
from undo import journal

WIDTH = 600
SIGNATURE, SIGNATURE_URL = "designed by LyeusV", "https://lyeusv.com"
PAD = 28
CHROMIUM = set(winApi.CHROMIUM)
RECALL_LIMIT = 8
READ_WAIT = 3  # seconds Enter waits for a chosen source that is still being read (the tab's link)

# LyeusV palette (web/src/lib/colors.ts); blends of it where the web has no shade.
PALETTES = {
    "dark": {"bg": "#191627", "card": "#211D35", "selected": "#302957", "cardLine": "#2A2338", "line": "#2A2338",
             "text": "#F2F1F3", "soft": "#CFC8E2", "muted": "#9A94AD", "faint": "#6B6580", "accent": "#A277FF",
             "accentText": "#FFFFFF", "key": "#2A2338", "keyLine": "#3A3150", "ok": "#5CC99A",
             "warn": "#FFB547", "error": "#E5484D", "chip": "#3A2F6B", "chipText": "#C9BBF5", "field": "#211D35"},
    "light": {"bg": "#F8F7FC", "card": "#FFFFFF", "selected": "#F3EEFF", "cardLine": "#E4DEF5", "line": "#DEDDDF",
              "text": "#191521", "soft": "#4A4458", "muted": "#7A7488", "faint": "#A8A3B5", "accent": "#5B2FD6",
              "accentText": "#FFFFFF", "key": "#F1ECFF", "keyLine": "#C9BBF5", "ok": "#2E9E6B",
              "warn": "#B7791F", "error": "#E5484D", "chip": "#F1ECFF", "chipText": "#5B2FD6", "field": "#FFFFFF"},
}


class Unavailable(Exception):
    """No tkinter or no display."""


def palette() -> dict:
    return PALETTES["light" if winApi.lightTheme() else "dark"]


def rowLayout(count: int, room: int) -> tuple[int, int]:
    """(card height, gap): two-line cards while they fit room, else one-line cards."""
    if count * 66 - 8 <= room:
        return 58, 8
    return max(34, min(44, (room + 4) // max(count, 1) - 4)), 4


def keyOf(keycode: int, keysym: str) -> str:
    """The letter or digit of an Alt+key press: Windows virtual key codes survive Turkish I and Caps Lock."""
    if os.name == "nt" and (65 <= keycode <= 90 or 48 <= keycode <= 57):
        return chr(keycode).lower()
    return {"\u0131": "i", "idotless": "i", "iabovedot": "i"}.get(keysym.lower(), keysym.lower())


def roundRows(w: int, h: int, r: float, fill: str, outline: str, width: float, bg: str) -> list[list[str]]:
    """Pixel rows of an anti-aliased rounded rectangle over bg (Tk on Windows draws polygons with steps)."""
    rgb = lambda c: tuple(int(c.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4))
    B, F, O = rgb(bg), rgb(fill), rgb(outline)
    hw, hh = w / 2, h / 2
    band = int(r + width + 2)

    def colour(i, j):
        dx = abs(i + 0.5 - hw) - (hw - r)
        dy = abs(j + 0.5 - hh) - (hh - r)
        d = (max(dx, 0.0) ** 2 + max(dy, 0.0) ** 2) ** 0.5 + min(max(dx, dy), 0.0) - r
        outer = min(max(0.5 - d, 0.0), 1.0)
        inner = min(max(0.5 - d - width, 0.0), 1.0)
        return "#%02x%02x%02x" % tuple(round(B[k] * (1 - outer) + F[k] * inner + O[k] * (outer - inner)) for k in range(3))

    def row(j):
        left = [colour(i, j) for i in range(min(band, w))]
        if w < 2 * len(left):
            return [colour(i, j) for i in range(w)]
        return left + [colour(len(left), j)] * (w - 2 * len(left)) + left[::-1]

    top = [row(j) for j in range(min(band, h))]
    if h < 2 * len(top):
        return [row(j) for j in range(h)]
    return top + [row(len(top))] * (h - 2 * len(top)) + top[::-1]


def keepCursorIn(entry) -> None:
    """Scroll a full Entry until the cursor and the letter before it show. Tk's own (tk::EntrySeeInsert) stops one letter
    short at the right edge: every second letter stayed hidden until the next one, which looked like a slow window."""
    width = entry.winfo_width() - int(entry.cget("insertwidth"))
    for _ in range(len(entry.get())):  # one letter is nearly always enough
        # not entry.bbox(): in tkinter that is the grid's; behind the last letter: that letter's box
        x, _y, w, _h = (int(n) for n in entry.tk.splitlist(entry.tk.call(entry, "bbox", "insert")))
        if x + (w if entry.index("insert") == entry.index("end") else 0) <= width:
            break
        left = entry.index("@0")
        entry.xview_scroll(1, "units")
        if entry.index("@0") == left:  # Tk leaves no gap at the end: this is as far as it goes
            break


class Popup:
    """One window, reused: open() fills it for one capture; closing hides it (warm) or ends the loop (cold)."""

    def __init__(self, root, brain: Path, warm: bool = False):
        import tkinter as tk
        import tkinter.font as tkfont
        self.tk, self.root, self.brain, self.warm = tk, root, Path(brain), warm
        journal.WRITER = "you"  # captures are the user's, also while an agent works
        self.P = palette()
        families = set(tkfont.families(root))
        base = "Segoe UI Variable Text" if "Segoe UI Variable Text" in families else \
            "Segoe UI" if "Segoe UI" in families else "TkDefaultFont"
        self.family = "Poppins" if "Poppins" in families else base
        self.brand = "Poppins SemiBold" if "Poppins SemiBold" in families else self.family
        self.measures, self.images = {}, {}
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.title = settings.title(self.brain)
        self.win.title(self.title)
        self.win.configure(bg=self.P["bg"])
        self.canvas = tk.Canvas(self.win, width=WIDTH, highlightthickness=0, bd=0, bg=self.P["bg"])
        self.canvas.pack(fill="both", expand=True)
        self.note = tk.StringVar(master=root)
        self.entry = tk.Entry(self.win, textvariable=self.note, font=self.font(15), fg=self.P["text"],
                              bg=self.P["field"], insertbackground=self.P["accent"], insertwidth=2,
                              selectbackground=self.P["selected"], selectforeground=self.P["text"], relief="flat",
                              bd=0, highlightthickness=0)
        self.hint = tk.Label(self.entry, bg=self.P["field"], fg=self.P["faint"], font=self.font(15), anchor="w",
                             bd=0, padx=0, cursor="xterm")
        self.hint.bind("<Button-1>", lambda _e: (self.entry.focus_set(), "break")[-1])
        self.note.trace_add("write", lambda *_: self.typed())
        self.entry.bindtags((*self.entry.bindtags(), "brainAfterKey"))  # last: Tk has put the letter in by then
        self.entry.bind_class("brainAfterKey", "<KeyPress>", lambda e: keepCursorIn(e.widget))
        self.viewer = None  # the window of an enlarged picture
        self.styled = self.isOpen = self.saving = False
        self.sources, self.results, self.context, self.mode, self.status, self.session = [], [], {}, "capture", None, None
        self.height = 200
        self.bindKeys()

    # ---------------------------------------------------------------- helpers
    def font(self, size: int, weight: str = "normal", family: str | None = None):
        return (family or self.family, size, weight)

    def measure(self, text: str, font) -> int:
        import tkinter.font as tkfont
        if font not in self.measures:
            self.measures[font] = tkfont.Font(root=self.root, font=font)
        return self.measures[font].measure(text)

    def fit(self, text: str, font, width: float) -> str:
        text = " ".join(str(text).split())
        if self.measure(text, font) <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if self.measure(text[:mid] + "\u2026", font) <= width:
                low = mid
            else:
                high = mid - 1
        return text[:low].rstrip() + "\u2026"

    def box(self, x, y, w, h, r, fill, outline, width=1.5):
        """An anti-aliased rounded rectangle (cached image); a polygon when images fail."""
        key = (int(w), int(h), r, fill, outline, width, self.P["bg"])
        if key not in self.images:
            try:
                image = self.tk.PhotoImage(master=self.root, width=int(w), height=int(h))
                image.put(" ".join("{" + " ".join(row) + "}" for row in roundRows(int(w), int(h), r, fill, outline,
                                                                                  width, self.P["bg"])))
            except Exception:
                image = None
            self.images[key] = image
        if self.images[key] is not None:
            return self.canvas.create_image(x, y, image=self.images[key], anchor="nw")
        rr = min(r, w / 2, h / 2)
        x2, y2 = x + w, y + h
        pts = [x + rr, y, x2 - rr, y, x2, y, x2, y + rr, x2, y2 - rr, x2, y2, x2 - rr, y2, x + rr, y2, x, y2,
               x, y2 - rr, x, y + rr, x, y]
        return self.canvas.create_polygon(pts, smooth=True, fill=fill, outline=outline, width=width)

    def thumb(self, image: dict, box=(56, 38)):
        if "thumb" not in image:
            try:
                full = self.tk.PhotoImage(master=self.root, data=base64.b64encode(image["png"]).decode("ascii"),
                                          format="png")
                factor = max(1, -(-full.width() // box[0]), -(-full.height() // box[1]))
                image["thumb"] = full.subsample(factor) if factor > 1 else full
            except Exception:
                image["thumb"] = None
        return image["thumb"]

    def enlarge(self, image: dict):
        """The picture alone over the whole monitor, as large as it is; a click or Esc goes back to the capture."""
        if self.viewer or self.saving:
            return "break"
        tk = self.tk
        area = winApi.workArea(getattr(self, "hwnd", 0), whole=True) or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        W, H = area[2] - area[0], area[3] - area[1]
        try:
            full = tk.PhotoImage(master=self.root, data=base64.b64encode(image["png"]).decode("ascii"), format="png")
        except tk.TclError:
            return "break"
        factor = max(1, -(-full.width() // W), -(-full.height() // H))
        view = self.viewer = tk.Toplevel(self.root, bg="#000000", cursor="hand2")
        view.withdraw()
        view.overrideredirect(True)
        view.geometry(f"{W}x{H}+{area[0]}+{area[1]}")
        picture = full.subsample(factor) if factor > 1 else full
        label = tk.Label(view, image=picture, bg="#000000", bd=0)
        label.picture = picture  # Tk keeps no reference of its own
        label.pack(expand=True)
        for seq in ("<Button-1>", "<Escape>", "<Return>", "<space>"):
            view.bind(seq, self.shrink)
        view.attributes("-topmost", True)
        view.deiconify()
        view.lift()
        view.focus_force()
        return "break"

    def shrink(self, _event=None):
        view, self.viewer = self.viewer, None
        if view:
            view.destroy()
            if self.isOpen:
                self.win.focus_force()
                self.entry.focus_set()
        return "break"

    # ---------------------------------------------------------------- open and close
    def warmUp(self) -> None:
        """Listener start: draw once unseen (rounded shapes, fonts), so the first press is nearly as fast as the
        others (~45 ms instead of ~115 ms). The window itself is not made yet: a hidden window made at start
        could take the keyboard focus (seen 2026-12-17 after `brain hotkey on` from a terminal)."""
        self.context = {}
        self.sources = src.build({}, {"text": "warm up", "files": [], "png": None}, True, window=True)
        self.sources[1]["pending"] = False
        for height in (58, 44, 40, 36):
            self.box(PAD, 0, WIDTH - 2 * PAD, height, 12, self.P["card"], self.P["cardLine"])
            self.box(PAD, 0, WIDTH - 2 * PAD, height, 12, self.P["selected"], self.P["accent"])
        self.draw()
        self.sources = []

    def open(self, context: dict, clip: dict | None, fresh: bool) -> None:
        """Show the window for one capture. context: {app, title, hwnd} of the window in front."""
        self.session = object()
        self.title = settings.title(self.brain)  # a warm window picks up a new `brain title`
        self.win.title(self.title)
        self.context, self.sequence = context, (clip or {}).get("sequence")
        app = (context.get("app") or "").lower()
        browser = app in CHROMIUM and bool(context.get("hwnd"))
        if browser:
            context["pageTitle"] = winApi.pageTitle(context.get("title", ""), app)
        picture = bool(context.get("hwnd")) and not winApi.isDesktop(context["hwnd"])
        self.sources = src.build(context, clip, fresh, browser=browser, window=picture)
        self.mode, self.results, self.picked, self.status = "capture", [], 0, None
        self.saving = self.done = False
        self.enterAt = None  # Enter was pressed at this time, before a chosen source was read
        self.awaited: dict = {}  # key -> label of the sources Enter waits for
        self.missed: list[str] = []  # labels of those that could not be read
        self.notes: dict = {}  # mode -> what is typed in it, while the other one shows
        self.note.set("")
        self.results_q = queue.Queue()
        self.startReaders(context, browser)
        self.draw()
        self.show()
        self.isOpen = True
        self.root.after(30, self.poll, self.session)

    def startReaders(self, context: dict, browser: bool) -> None:
        session, hwnd, app = self.session, context.get("hwnd"), context.get("app", "")

        def url():
            self.results_q.put((session, "url", winApi.browserUrl(hwnd, app)))

        def picture():
            self.results_q.put((session, "image", winApi.windowImage(hwnd)))
        if browser:
            threading.Thread(target=url, daemon=True).start()
        if hwnd and not winApi.isDesktop(hwnd):
            threading.Thread(target=picture, daemon=True).start()

    def poll(self, session) -> None:
        if session is not self.session or not self.isOpen:
            return
        changed = False
        while True:
            try:
                got, kind, value = self.results_q.get_nowait()
            except queue.Empty:
                break
            if got is not session:
                continue
            changed = True
            if kind == "url":
                src.resolve(self.sources, src.KEYS["page"], value, self.context.get("pageTitle", ""))
            elif kind == "image":
                src.resolve(self.sources, src.KEYS["window"], image=value)
            elif kind == "saved":
                self.saved(value)
        if changed and self.mode == "capture":
            self.draw()
        if self.enterAt is not None and (not src.reading(self.sources) or time.monotonic() - self.enterAt > READ_WAIT):
            src.giveUp(self.sources)
            read = {s["key"] for s in self.sources if not s["pending"]}
            self.enterAt, self.missed = None, [label for key, label in self.awaited.items() if key not in read]
            self.enter()
        if any(s["pending"] for s in self.sources) or self.saving:
            self.root.after(30, self.poll, session)

    def show(self) -> None:
        tk = self.tk
        hwnd = self.context.get("hwnd")
        work = winApi.workArea(hwnd) if os.name == "nt" else None
        if not work:
            work = (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        left, top, right, bottom = work
        x = left + max(0, (right - left - WIDTH) // 2)
        y = top + max(0, int((bottom - top) * 0.2))
        try:
            self.win.attributes("-alpha", 0.0)
            self.win.attributes("-topmost", True)
        except tk.TclError:
            pass
        if not (os.name == "nt" and self.styled):  # a styled window is placed by SetWindowPos only (see resize)
            self.win.geometry(f"{WIDTH}x{self.height}+{x}+{y}")
        self.win.deiconify()
        if os.name == "nt":
            try:
                if not self.styled:
                    self.hwnd = winApi.borderless(self.win, self.P["bg"] == PALETTES["dark"]["bg"])
                    self.styled = True
                winApi.place(self.win, x, y, WIDTH, self.height)
                winApi.focus(self.hwnd)
            except Exception:
                pass
        self.win.lift()
        self.win.focus_force()
        self.entry.focus_set()
        self.fade(0.0)

    def fade(self, alpha: float, out: bool = False) -> None:
        alpha = max(0.0, min(1.0, alpha))
        try:
            self.win.attributes("-alpha", alpha)
        except self.tk.TclError:
            return
        if out:
            if alpha <= 0:
                self.hide()
            else:
                self.root.after(10, self.fade, alpha - 0.34, True)
        elif alpha < 1:
            self.root.after(10, self.fade, alpha + 0.5)

    def close(self, _event=None):
        worker = getattr(self, "worker", None)
        if self.saving and worker and worker.is_alive():  # closes when it is saved; a save that fails must be seen
            return "break"
        if self.isOpen:
            self.saving = True  # a queued Enter during the fade saves nothing
            self.fade(1.0, out=True)
        return "break"

    def hide(self) -> None:
        self.isOpen = False
        self.session = None
        self.shrink()
        self.win.withdraw()
        for s in getattr(self, "sources", []):
            if s.get("image"):
                s["image"].pop("thumb", None)
        self.sources = []
        if not self.warm:
            self.root.quit()

    # ---------------------------------------------------------------- drawing
    def draw(self) -> None:
        c, P = self.canvas, self.P
        c.delete("all")
        W, pad = WIDTH, PAD
        y = 34
        brand = self.font(16, "bold", self.brand)
        name = self.fit(self.title, brand, W // 2)
        c.create_text(pad, y, text=name, anchor="w", fill=P["accent"], font=brand)
        if self.mode == "recall":
            x = pad + self.measure(name, brand) + 8
            c.create_text(x, y, text="\u00b7  Recall", anchor="w", fill=P["text"], font=self.font(16, "normal", self.brand))
        closeItem = c.create_text(W - pad, y, text="\u00d7", anchor="e", fill=P["muted"], font=self.font(20))
        c.tag_bind(closeItem, "<Button-1>", self.close)
        c.tag_bind(closeItem, "<Enter>", lambda _e: c.itemconfigure(closeItem, fill=P["text"]))
        c.tag_bind(closeItem, "<Leave>", lambda _e: c.itemconfigure(closeItem, fill=P["muted"]))
        app = self.context.get("app") or ""
        if app:
            c.create_text(W - pad - 30, y, text=self.fit(app, self.font(11), W // 3), anchor="e", fill=P["muted"],
                          font=self.font(11))
        y = 64
        self.box(pad, y, W - 2 * pad, 56, 14, P["field"], P["accent"])
        c.create_window(pad + 18, y + 12, window=self.entry, anchor="nw", width=W - 2 * pad - 36, height=32)
        self.updateHint()
        y += 56 + 18
        y = self.drawRecall(y) if self.mode == "recall" else self.drawSources(y)
        y = self.drawFooter(y + 4)
        self.height = y
        c.configure(height=y)
        c.create_rectangle(0, 0, W - 1, y - 1, outline=P["line"])
        if self.isOpen:
            self.resize(y)

    def resize(self, height: int) -> None:
        """New height, same place. Windows: SetWindowPos, since Tk's geometry adds the removed frame (16 px)."""
        try:
            if os.name == "nt" and self.styled:
                winApi.place(self.win, self.win.winfo_rootx(), self.win.winfo_rooty(), WIDTH, height)
            else:
                self.win.geometry(f"{WIDTH}x{height}")
        except Exception:
            pass

    def drawSources(self, y: int) -> int:
        c, P, W, pad = self.canvas, self.P, WIDTH, PAD
        if not self.sources:
            c.create_text(pad, y + 4, anchor="w", fill=P["muted"], font=self.font(11),
                          text="Nothing copied: your note is saved as a text card")
            return y + 22
        c.create_text(pad, y + 4, anchor="w", text="Sources \u00b7 pick any", fill=P["muted"], font=self.font(11))
        y += 22
        height, gap = rowLayout(len(self.sources), 520)
        compact = height < 50
        nameFont, detailFont, badgeFont = self.font(12, "bold"), self.font(11), self.font(10, "bold")
        for s in self.sources:
            on, middle = s["on"], y + height / 2
            item = self.box(pad, y, W - 2 * pad, height, 12, P["selected"] if on else P["card"],
                            P["accent"] if on else P["cardLine"])
            items = [item]
            cx = pad + 26
            if on:
                items.append(c.create_oval(cx - 9, middle - 9, cx + 9, middle + 9, fill=P["accent"], outline=""))
                items.append(c.create_text(cx, middle, text="\u2713", fill=P["accentText"], font=self.font(10, "bold")))
            else:
                items.append(c.create_oval(cx - 9, middle - 9, cx + 9, middle + 9, outline=P["faint"], width=1.5))
            textX, right = cx + 22, W - pad - 14
            keys = "Alt+" + s["key"].upper()
            badgeW = self.measure(keys, badgeFont) + 16
            self.box(right - badgeW, middle - 11, badgeW, 22, 6, P["chip"] if on else P["key"],
                     P["accent"] if on else P["keyLine"], 1)
            items.append(c.create_text(right - badgeW / 2, middle, text=keys, font=badgeFont,
                                       fill=P["chipText"] if on else P["muted"]))
            right -= badgeW + 12
            image = s.get("image")
            thumb = self.thumb(image, (56, height - 14)) if image else None
            if thumb:
                shown = c.create_image(right, middle, image=thumb, anchor="e")
                c.tag_bind(shown, "<Button-1>", lambda _e, i=image: self.enlarge(i))  # the rest of the row picks the source
                c.tag_bind(shown, "<Enter>", lambda _e: c.configure(cursor="hand2"))
                c.tag_bind(shown, "<Leave>", lambda _e: c.configure(cursor=""))
                right -= thumb.width() + 12
            if s["pending"]:
                detail = "reading the tab\u2026" if s["kind"] == "url" else "taking the picture\u2026"
            elif s["kind"] == "url":
                detail = s["value"]
            elif s["kind"] == "text":
                detail = " ".join(s["value"].split())[:300]
            else:
                detail = s["title"] or s["value"]
            if s["warns"]:
                detail = "\u26a0 " + detail
            name = s["label"] + (f" \u00b7 {s['title']}" if s["kind"] == "url" and s["title"] else "")
            if compact:
                label = self.fit(name, nameFont, (right - textX) * 0.55)
                items.append(c.create_text(textX, middle, anchor="w", font=nameFont, text=label,
                                           fill=P["text"] if on else P["soft"]))
                dx = textX + self.measure(label, nameFont) + 10
                items.append(c.create_text(dx, middle, anchor="w", font=detailFont, text=self.fit(detail, detailFont, right - dx),
                                           fill=P["soft"] if on else P["muted"]))
            else:
                items.append(c.create_text(textX, middle - 10, anchor="w", font=nameFont, text=self.fit(name, nameFont, right - textX),
                                           fill=P["text"] if on else P["soft"]))
                items.append(c.create_text(textX, middle + 11, anchor="w", font=detailFont,
                                           text=self.fit(detail, detailFont, right - textX),
                                           fill=P["soft"] if on else P["muted"]))
            for it in items:
                c.tag_bind(it, "<Button-1>", lambda _e, k=s["key"]: self.toggle(k))
                c.tag_bind(it, "<Enter>", lambda _e: c.configure(cursor="hand2"))
                c.tag_bind(it, "<Leave>", lambda _e: c.configure(cursor=""))
            y += height + gap
        warns = src.warnings(self.sources)
        if warns:
            y += 2
            c.create_text(pad, y + 8, anchor="w", fill=P["warn"], font=self.font(11),
                          text=self.fit("Warning: " + "; ".join(dict.fromkeys(warns)), self.font(11), W - 2 * pad))
            y += 20
        return y

    def drawRecall(self, y: int) -> int:
        c, P, W, pad = self.canvas, self.P, WIDTH, PAD
        query = self.note.get().strip()
        if len(query) < 2:
            c.create_text(pad, y + 4, anchor="w", fill=P["muted"], font=self.font(11),
                          text="Type at least 2 letters: every word must appear in the note")
            return y + 22
        if not self.results:
            c.create_text(pad, y + 4, anchor="w", fill=P["muted"], font=self.font(11), text="No note found")
            return y + 22
        nameFont, detailFont = self.font(12, "bold"), self.font(11)
        for n, r in enumerate(self.results):
            on = n == self.picked
            item = self.box(pad, y, W - 2 * pad, 52, 12, P["selected"] if on else P["card"],
                            P["accent"] if on else P["cardLine"])
            items = [item,
                     c.create_text(pad + 16, y + 16, anchor="w", font=nameFont, fill=P["text"] if on else P["soft"],
                                   text=self.fit(r["path"], nameFont, W - 2 * pad - 32)),
                     c.create_text(pad + 16, y + 36, anchor="w", font=detailFont, fill=P["muted"],
                                   text=self.fit(r["snippet"], detailFont, W - 2 * pad - 32))]
            for it in items:
                c.tag_bind(it, "<Button-1>", lambda _e, k=n: self.openNote(k))
            y += 58
        return y

    def drawFooter(self, y: int) -> int:
        c, P, W, pad = self.canvas, self.P, WIDTH, PAD
        c.create_line(pad, y, W - pad, y, fill=P["line"])
        fy = y + 26
        right = W - pad
        caps = [("\u21b5", "Open" if self.mode == "recall" else "Save"), ("esc", "Close")]
        caps.append(("Ctrl F", "Capture") if self.mode == "recall" else ("Ctrl F", "Recall"))
        for key, label in caps:
            lw = self.measure(label, self.font(11))
            c.create_text(right, fy, text=label, anchor="e", fill=P["soft"], font=self.font(11))
            kw = self.measure(key, self.font(10, "bold")) + 14
            x2 = right - lw - 7
            self.box(x2 - kw, fy - 11, kw, 22, 6, P["key"], P["keyLine"], 1)
            c.create_text(x2 - kw / 2, fy, text=key, fill=P["soft"], font=self.font(10, "bold"))
            right = x2 - kw - 16
        text, color = self.status or (("\u2191\u2193 choose a note" if self.mode == "recall" else
                                       "Alt + key: choose sources" if self.sources else "Enter saves the note"),
                                      "muted")
        c.create_text(pad, fy, anchor="w", fill=P[color], font=self.font(11, "bold" if color != "muted" else "normal"),
                      text=self.fit(text, self.font(11), right - pad - 4))
        sig = c.create_text(W - pad, fy + 26, anchor="e", text=SIGNATURE, fill=P["faint"], font=self.font(9))
        c.tag_bind(sig, "<Button-1>", lambda _e: webbrowser.open(SIGNATURE_URL))
        c.tag_bind(sig, "<Enter>", lambda _e: (c.itemconfigure(sig, fill=P["accent"]), c.configure(cursor="hand2")))
        c.tag_bind(sig, "<Leave>", lambda _e: (c.itemconfigure(sig, fill=P["faint"]), c.configure(cursor="")))
        return fy + 42

    def typed(self) -> None:
        self.updateHint()
        if self.mode == "recall" and self.isOpen:
            session = self.session
            self.root.after(160, lambda q=self.note.get(): self.search(q, session))

    def updateHint(self) -> None:
        if self.note.get():
            self.hint.place_forget()
        else:
            self.hint.configure(text="Search your brain\u2026" if self.mode == "recall" else
                                "Why are you saving this?" if any(s["on"] for s in self.sources) else
                                "What's on your mind?")
            self.hint.place(x=3, y=0, relheight=1, relwidth=1)

    # ---------------------------------------------------------------- actions
    def bindKeys(self) -> None:
        w = self.win
        for seq in ("<Return>", "<KP_Enter>"):
            w.bind(seq, self.enter)
        w.bind("<Escape>", self.escape)
        w.bind("<Control-f>", self.switch)
        w.bind("<Control-F>", self.switch)
        w.bind("<Down>", lambda _e: self.move(1))
        w.bind("<Up>", lambda _e: self.move(-1))
        for target in (w, self.entry):
            target.bind("<Alt-KeyPress>", self.altKey)
        w.protocol("WM_DELETE_WINDOW", self.close)
        drag = {}

        def start(event):
            if self.canvas.find_withtag("current") and self.canvas.tag_bind(self.canvas.find_withtag("current")[0]):
                return
            if os.name == "nt" and self.styled:
                winApi.dragMove(self.hwnd)  # Windows moves it (smooth); returns when the button is up
                self.entry.focus_set()
                return
            drag.update(x=event.x_root - self.win.winfo_x(), y=event.y_root - self.win.winfo_y())

        def move(event):
            if drag:
                self.win.geometry(f"+{event.x_root - drag['x']}+{event.y_root - drag['y']}")

        def end(_event):
            drag.clear()
            if not self.viewer:  # a click on a picture just gave the keys to its window
                self.entry.focus_set()
        self.canvas.bind("<ButtonPress-1>", start)
        self.canvas.bind("<B1-Motion>", move)
        self.canvas.bind("<ButtonRelease-1>", end)

    def escape(self, event):
        if event.state & 0x20005:  # Shift, Ctrl or Alt held: not a plain Esc
            return None
        return self.shrink() if self.viewer else self.close()

    def altKey(self, event):
        if not self.isOpen or self.mode != "capture":
            return None
        if src.toggle(self.sources, keyOf(event.keycode, event.keysym)):
            self.status = None
            self.draw()
            return "break"
        return None

    def toggle(self, key: str):
        if self.mode == "capture" and not self.saving:
            src.toggle(self.sources, key)
            self.status = None
            self.draw()
            self.entry.focus_set()
        return "break"

    def setStatus(self, text: str, color: str = "error") -> None:
        self.status = (text, color)
        self.draw()

    def enter(self, _event=None):
        if self.mode == "recall":
            return self.openNote(self.picked)
        if self.saving or not self.isOpen:
            return "break"
        if self.enterAt is not None:
            return "break"
        if src.reading(self.sources):  # poll() goes on when it is read
            self.enterAt, self.awaited = time.monotonic(), {s["key"]: s["label"] for s in self.sources if s["on"] and s["pending"]}
            self.setStatus(f"Reading {', '.join(self.awaited.values())}\u2026", "muted")
            return "break"
        chosen = src.chosen(self.sources)
        why = self.note.get().strip()
        if not (chosen["urls"] or chosen["text"] or chosen["files"] or chosen["images"] or why):
            self.setStatus("Write a note or choose a source")
            return "break"
        self.saving = True
        self.setStatus("Saving\u2026", "muted")
        session, clipUsed = self.session, src.usesClipboard(self.sources)
        app = self.context.get("app", "")

        def work():
            try:
                result = (True, cap.captureSelection(self.brain, chosen["urls"], chosen["text"], chosen["files"],
                                                     chosen["images"], why, app))
                if clipUsed:
                    src.rememberClipboard(paths.DATA_DIR, self.sequence)
            except (Exception, SystemExit) as e:  # shown in the window; nothing is lost, the user can try again
                result = (False, str(e) or type(e).__name__)
            self.results_q.put((session, "saved", result))
        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self.root.after(30, self.poll, session)
        return "break"

    def saved(self, result) -> None:
        ok, message = result
        if not ok:
            self.saving = False
            self.setStatus("Not saved: " + message)
            return
        self.setStatus(f"\u2713  Saved without {', '.join(self.missed)}: could not be read" if self.missed else "\u2713  Saved to your brain", "ok")
        self.root.after(2000 if self.missed else 350, lambda s=self.session: self.close() if s is self.session else None)  # not one opened since

    def switch(self, _event=None):
        if self.saving or not self.isOpen:
            return "break"
        self.notes[self.mode] = self.note.get()
        self.mode = "capture" if self.mode == "recall" else "recall"
        self.status, self.results, self.picked = None, [], 0
        self.note.set(self.notes.get(self.mode, ""))
        self.draw()
        self.entry.focus_set()
        return "break"

    def search(self, query: str, session) -> None:
        if session is not self.session or self.mode != "recall" or query != self.note.get():
            return
        try:
            from web.panels import search
            from web.store import Store
            found = search.data(Store(self.brain), {"q": query, "prefix": "1"})["results"][:RECALL_LIMIT]
            for r in found:  # a card's snippet starts with its frontmatter: show the text after it
                r["snippet"] = re.sub(r"^(\.\.\.)?\s*---.*?---\s*", "", r["snippet"], flags=re.S) or r["snippet"]
        except Exception as e:
            self.setStatus(f"Search failed: {e}")
            return
        self.results, self.picked = found, 0
        self.draw()

    def move(self, step: int):
        if self.mode == "recall" and self.results:
            self.picked = (self.picked + step) % len(self.results)
            self.draw()
        return "break"

    def openNote(self, index: int):
        if not self.results:
            return "break"
        path = (self.brain / self.results[index]["path"]).resolve()
        try:
            if not path.is_relative_to(self.brain.resolve()):
                raise ValueError("outside the brain")
            if os.name == "nt":
                os.startfile(str(path))
            else:
                import subprocess
                subprocess.Popen(["xdg-open", str(path)])
        except (OSError, ValueError) as e:
            self.setStatus(f"Cannot open: {e}")
            return "break"
        self.close()
        return "break"


def gather(copied: tuple | None = None) -> tuple[dict, dict | None, bool]:
    """(window in front, clipboard, clipboard is fresh) at the moment of the key press. copied: see sources.isFresh."""
    context = winApi.foreground()
    if context.get("pid") == os.getpid():
        context = {}  # our own window was in front: no source program
    clip = winApi.clipboard()
    fresh = bool(clip) and src.isFresh(clip.get("sequence"), src.lastClipboard(paths.DATA_DIR), copied, time.monotonic())
    return context, clip, fresh


def openCold(brain: Path, context: dict | None = None, clip: dict | None = None, fresh: bool = True) -> None:
    """`brain capture --ask`: a window of its own (no listener). Raises Unavailable without tkinter or display."""
    try:
        import tkinter as tk
    except ImportError as e:
        raise Unavailable(str(e))
    winApi.dpiUnaware()
    try:
        root = tk.Tk()
    except tk.TclError as e:
        raise Unavailable(str(e))
    root.withdraw()
    if context is None:
        context, clip, fresh = gather()
        if sys.platform != "win32":
            try:
                clip, fresh = {"text": root.clipboard_get(), "files": [], "png": None}, True
            except tk.TclError:
                clip = None
        context = {k: v for k, v in context.items() if k != "hwnd"}  # the terminal itself: no picture, no tab
    popup = Popup(root, brain, warm=False)
    popup.open(context, clip, fresh)
    root.mainloop()
    if worker := getattr(popup, "worker", None):  # Esc right after Enter: what was saved is saved before the program ends
        worker.join(60)
    root.destroy()
