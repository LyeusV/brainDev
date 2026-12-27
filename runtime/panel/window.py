"""A free window (type: window): a page an agent wrote, in the note's first ```html block. It is shown closed in: a frame of its own with
no origin (CSP sandbox), nothing may be loaded or sent, and it can write nothing. It sees the notes named in `reads:`, once the user
has allowed exactly these on the page (settings.json, "panelReads").

Every script of it runs only by its hash and begins with GUARD: a frame the window makes inside itself can run no other
script, so no script ever gets hold of WebRTC, the one way out that no CSP closes. What is left: the browser may look up the name of
an address the window tries to go to; nothing is sent there."""

import base64
import hashlib
import re

from panel import text as panelText

GUARD = 'for (const k of ["RTCPeerConnection", "webkitRTCPeerConnection", "mozRTCPeerConnection"]) { try { delete self[k]; } catch {} if (self[k]) self[k] = undefined; }\n'
START = """
const subs = [];
let got = false;
window.brain = { notes: {}, today: "", lang: "en", dark: false, ready(run) { subs.push(run); if (got) run(window.brain); } };
addEventListener("message", (e) => {
  if (e.source !== parent || !e.data || !e.data.brain) return;
  Object.assign(window.brain, e.data.brain);
  for (const [k, v] of Object.entries(e.data.colors || {})) document.documentElement.style.setProperty(k, v);
  document.documentElement.style.colorScheme = window.brain.dark ? "dark" : "light";
  got = true;
  subs.forEach((run) => run(window.brain));
});
let height = 0;
setInterval(() => { const h = document.documentElement.offsetHeight; if (h !== height) parent.postMessage({ height: height = h }, "*"); }, 300);
parent.postMessage("ready", "*");
"""
STYLE = ('html { font: 15px/1.55 system-ui, "Segoe UI", sans-serif; color: var(--c-text); background: transparent; } body { margin: 0; overflow-wrap: anywhere; } '
         "a { color: var(--c-primaryText); }")
SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)
RUNS = re.compile(r"""(?i)^(?:|module|(?:text|application)/(?:java|ecma)script)$""")
BLOCK = re.compile(r"(?ms)^```html[ \t]*\n(.*?)^```[ \t]*$")


def reads(text: str) -> list[str]:
    head, _ = panelText.front(text)
    return sorted({p.strip().strip("/") for p in head.get("reads", "").split(",") if p.strip()})


def source(text: str) -> str:
    m = BLOCK.search(text)
    return m[1] if m else ""


def build(text: str) -> tuple[str, str]:
    """(the page, its Content-Security-Policy)."""
    hashes = []

    def guarded(code: str) -> str:
        code = GUARD + code
        hashes.append("'sha256-" + base64.b64encode(hashlib.sha256(code.encode("utf-8")).digest()).decode() + "'")
        return code

    def script(m: re.Match) -> str:
        kind = re.search(r"""(?i)\btype\s*=\s*["']?([^"'\s>]*)""", m[1])
        return m[0] if not RUNS.match(kind[1] if kind else "") else f"<script{m[1]}>{guarded(m[2])}</script>"
    start = f"<!DOCTYPE html>\n<meta charset=\"utf-8\"><style>{STYLE}</style><script>{guarded(START)}</script>\n"
    page = start + SCRIPT.sub(script, source(text).replace("\r\n", "\n"))
    return page, (f"sandbox allow-scripts; default-src 'none'; script-src {' '.join(hashes)}; style-src 'unsafe-inline'; img-src data:; font-src data:; "
                  "media-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'self'")
