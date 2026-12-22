// Notes as HTML: marked, then DOMPurify (a note is data, never code). [[wiki links]] become note links.
// A line end is a line end (breaks), as in the editor and in Obsidian.
import { marked } from "marked";
import DOMPurify from "dompurify";
import { prepare, keepGaps } from "./mdTasks";
export { taskLines, flipTask, pageOf } from "./mdTasks";

marked.setOptions({ gfm: true, breaks: true });

/** The note a [[link]] means: its path, the end of its path, or its name; never only a part of a name. */
export function linked<T extends { path: string }>(notes: T[], target: string): T | undefined {
  const want = target.toLowerCase().replace(/\\/g, "/").replace(/^\/+|\.md$/g, "");
  const path = (n: T) => n.path.toLowerCase().replace(/\.md$/, "");
  return notes.find((n) => path(n) === want) ?? notes.find((n) => path(n).endsWith("/" + want));
}

let source = "";  // the note being drawn: its pictures are looked for next to it first

/** from: the note's path. */
export function render(text: string, from = ""): string {
  source = from;
  const html = marked.parser(keepGaps(marked.lexer(prepare(text))));
  return DOMPurify.sanitize(html, { ADD_ATTR: ["data-wiki", "target", "rel"] });
}

/** A picture's address in a note is a file of the brain; one on the web stays as written (the page loads nothing from there). */
function picture(img: Element): void {
  const src = img.getAttribute("src") ?? "";
  if (src && !/^[a-z][a-z0-9+.-]*:/i.test(src)) {
    let name = src;
    try { name = decodeURIComponent(src); } catch { /* a plain % in the name */ }
    img.setAttribute("src", "/api/files/raw?" + new URLSearchParams({ name, from: source }));
  }
  const alt = (img.getAttribute("alt") ?? "").match(/^(.*)\|(\d{1,4})(?:x\d{1,4})?$/);  // |300: its width
  if (alt) { img.setAttribute("alt", alt[1]); img.setAttribute("width", alt[2]); }
  img.setAttribute("loading", "lazy");
}

DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "IMG") picture(node);
  if (node.tagName === "INPUT") node.removeAttribute("disabled");  // task boxes: Notes flips the line on click
  if (node.tagName === "A" && node.getAttribute("href")?.match(/^https?:/)) {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});
