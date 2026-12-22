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

export function render(text: string): string {
  const html = marked.parser(keepGaps(marked.lexer(prepare(text))));
  return DOMPurify.sanitize(html, { ADD_ATTR: ["data-wiki", "target", "rel"] });
}

DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "INPUT") node.removeAttribute("disabled");  // task boxes: Notes flips the line on click
  if (node.tagName === "A" && node.getAttribute("href")?.match(/^https?:/)) {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});
