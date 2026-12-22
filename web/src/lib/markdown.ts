// Notes as HTML: marked, then DOMPurify (a note is data, never code). [[wiki links]] become note links.
// A line end is a line end (breaks), as in the editor and in Obsidian.
import { marked } from "marked";
import DOMPurify from "dompurify";
import { prepare } from "./mdTasks";
export { taskLines, flipTask, pageOf, withTitle } from "./mdTasks";

marked.setOptions({ gfm: true, breaks: true });

export function render(text: string): string {
  const html = marked.parse(prepare(text), { async: false }) as string;
  return DOMPurify.sanitize(html, { ADD_ATTR: ["data-wiki", "target", "rel"] });
}

DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "INPUT") node.removeAttribute("disabled");  // task boxes: Notes flips the line on click
  if (node.tagName === "A" && node.getAttribute("href")?.match(/^https?:/)) {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});
