"""A free window (type: window): a page an agent wrote, in the note's first ```html block. It is shown closed in: a frame of its own with
no origin (CSP sandbox), nothing may be loaded or sent, and it can write nothing. It sees the notes named in `reads:`, once the user
has allowed exactly these on the page (settings.json, "panelReads").

Connection-Allowlist (Edge, Chrome) closes every way out: nothing is loaded, looked up or opened in a new tab. For browsers that do not
know it: every script runs only by its hash and begins with GUARD, so a frame the window makes inside itself can run no other script and
no script gets hold of WebRTC, which no CSP closes; the second script-src takes no script with an address, whatever its hash. There a
window that means harm can still get text out: in names it makes the browser look up, in a page to load ahead, in a link the user opens
in a new tab."""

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
OPENS, CLOSES = re.compile(r"<script\b", re.I), re.compile(r"</script\s*>", re.I)
RUNS = re.compile(r"""(?i)^(?:|module|(?:text|application)/(?:java|ecma)script)$""")
HEADERS = {"X-Frame-Options": "SAMEORIGIN", "X-DNS-Prefetch-Control": "off", "Connection-Allowlist": "()"}


def reads(text: str) -> list[str]:
    head, _ = panelText.front(text)
    return sorted({p.strip().strip("/") for p in head.get("reads", "").split(",") if p.strip()})


def source(text: str) -> str:
    lines = [x.rstrip() for x in text.split("\n")]
    if "```html" not in lines:
        return ""
    start = lines.index("```html") + 1
    end = next((n for n in range(start, len(lines)) if lines[n] == "```"), None)
    return "" if end is None else "".join(x + "\n" for x in text.split("\n")[start:end])


def scripts(html: str, change) -> str:
    """html with change(what is in the tag, code) in the place of each script."""
    out, at = [], 0
    while m := OPENS.search(html, at):
        tag = html.find(">", m.end())
        end = CLOSES.search(html, tag + 1) if tag >= 0 else None
        if not end:
            break
        out += [html[at:m.start()], change(html[m.end():tag], html[tag + 1:end.start()]) or html[m.start():end.end()]]
        at = end.end()
    return "".join([*out, html[at:]])


def build(text: str) -> tuple[str, str]:
    """(the page, its Content-Security-Policy)."""
    hashes = []

    def guarded(code: str) -> str:
        code = GUARD + code
        hashes.append("'sha256-" + base64.b64encode(hashlib.sha256(code.encode("utf-8")).digest()).decode() + "'")
        return code

    def script(tag: str, code: str) -> str | None:
        kind = re.search(r"""(?i)\btype\s*=\s*["']?([^"'\s>]*)""", tag)
        return f"<script{tag}>{guarded(code)}</script>" if RUNS.match(kind[1] if kind else "") else None
    start = f"<!DOCTYPE html>\n<meta charset=\"utf-8\"><style>{STYLE}</style><script>{guarded(START)}</script>\n"
    page = start + scripts(source(text).replace("\r\n", "\n"), script)
    return page, (f"sandbox allow-scripts; default-src 'none'; script-src {' '.join(hashes)}; style-src 'unsafe-inline'; img-src data:; font-src data:; "
                  "media-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'self', script-src 'unsafe-inline'")
