// Notes as HTML: marked, then DOMPurify (a note is data, never code). [[wiki links]] become note links.
// A line end is a line end (breaks), as in the editor and in Obsidian.
import { marked } from "marked";
import DOMPurify from "dompurify";
import { api } from "./api";
import { prepare, keepGaps, fileUrl } from "./mdTasks";
export { taskLines, flipTask, pageOf, withPicture } from "./mdTasks";

marked.setOptions({ gfm: true, breaks: true });

/** The note a [[link]] means: its path, the end of its path, or its name; never only a part of a name. */
export function linked<T extends { path: string }>(notes: T[], target: string): T | undefined {
  const want = target.toLowerCase().replace(/\\/g, "/").replace(/^\/+|\.md$/g, "");
  const path = (n: T) => n.path.toLowerCase().replace(/\.md$/, "");
  return notes.find((n) => path(n) === want) ?? notes.find((n) => path(n).endsWith("/" + want));
}

/** The address of a Markdown link inside the brain, seen from the note it stands in: ../a/b.md in notes/x.md is a/b.md. */
export function resolved(href: string, from: string): string {
  let name = href.replace(/[?#].*$/, "");
  try { name = decodeURIComponent(name); } catch { /* a plain % in the name */ }
  const parts = name.startsWith("/") ? [] : from.split("/").slice(0, -1);
  for (const p of name.split("/")) { if (p === "..") parts.pop(); else if (p && p !== ".") parts.push(p); }
  return parts.join("/");
}

let source = "";  // the note being drawn: its pictures are looked for next to it first

/** from: the note's path. front false: see prepare. */
export function render(text: string, from = "", front = true): string {
  source = from;
  const html = marked.parser(keepGaps(marked.lexer(prepare(text, front))));
  // no style sheets and no popovers: they reach out of the note (inline styles stay inside it: .md in app.css)
  return DOMPurify.sanitize(html, { ADD_ATTR: ["data-wiki", "target", "rel"], FORBID_TAGS: ["style", "map", "area"],
    FORBID_ATTR: ["popover", "popovertarget", "popovertargetaction", "autofocus", "usemap", "srcset", "poster", "background", "autoplay", "loop"] });
}

/** The address of a picture, video or sound in a note is a file of the brain; one on the web stays as written (the page loads nothing from there). */
function picture(img: Element): void {
  const src = img.getAttribute("src") ?? "";
  if (src && !/^[a-z][a-z0-9+.-]*:/i.test(src)) {
    let name = src;
    try { name = decodeURIComponent(src); } catch { /* a plain % in the name */ }
    img.setAttribute("src", "/api/files/raw?" + new URLSearchParams({ name, from: source }));
  }
  const named = img.tagName === "IMG" ? "alt" : "title", alt = (img.getAttribute(named) ?? "").match(/^(.*)\|(\d{1,4})(?:x\d{1,4})?$/);  // |300: its width
  if (alt) { img.setAttribute(named, alt[1]); img.setAttribute("width", alt[2]); }
  if (img.tagName === "IMG") img.setAttribute("loading", "lazy");
  else for (const [k, v] of [["controls", ""], ["playsinline", ""], ["preload", "metadata"]]) img.setAttribute(k, v);
}

/** A link that would leave the page for an address the server does not have: [[other]] and [text](other.md) open the note
 *  (data-wiki: the view's click), a picture or PDF opens as it is, [text](#part) goes nowhere (the notes' headings have no names). */
function link(a: Element): void {
  const href = a.getAttribute("href") ?? "", wiki = a.getAttribute("data-wiki");
  if (/^https?:/i.test(href)) {
    a.setAttribute("target", "_blank");
    a.setAttribute("rel", "noopener noreferrer");
  } else if (wiki !== null || (href && !/^[a-z][a-z0-9+.-]*:/i.test(href))) {
    const name = wiki ?? resolved(href, source), file = fileUrl(wiki ?? "/" + name, source, a.getAttribute("data-part") ?? href.split("#")[1]);
    a.setAttribute("href", file || "#");
    if (file) { a.setAttribute("target", "_blank"); a.removeAttribute("data-wiki"); }
    else if (wiki === null) a.setAttribute("data-wiki", href.startsWith("#") ? "" : name);
  }
}

/** What a click on a link with data-wiki opens: the note's path; else that of another file of that name (a table, a text),
 *  asked from the server; "" when there is none. */
export async function wikiTarget(notes: { path: string }[], name: string, from: string,
  ask: (panel: string, query: Record<string, string>) => Promise<any> = api.panel): Promise<{ note?: string; file?: string }> {
  const note = linked(notes, name)?.path;
  if (note || !/\.\w{1,8}$/.test(name)) return { note };
  try { return { file: (await ask("files", { name, from })).path }; }
  catch (e) { if ((e as { code?: string }).code === "notFound") return {}; throw e; }
}

DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (/url|image|\\/i.test(node.getAttribute("style") ?? "")) node.removeAttribute("style");  // it would ask an address of this page by itself
  if (/^(IMG|VIDEO|AUDIO|SOURCE)$/.test(node.tagName)) picture(node);
  if (node.tagName === "INPUT" && !node.hasAttribute("data-task")) node.setAttribute("disabled", "");  // task boxes: Notes flips the line on click
  if (node.tagName === "A") link(node);
  if (/^T[DH]$/.test(node.tagName) && (node.textContent ?? "").trim().length <= 18) node.classList.add("short");  // never two lines (app.css)
  if (node.tagName === "a") { node.removeAttribute("href"); node.removeAttribute("xlink:href"); }  // in a drawing (SVG): it would leave the page in this tab
});
