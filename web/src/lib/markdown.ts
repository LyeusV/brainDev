// Notes as HTML: marked, then DOMPurify (a note is data, never code). [[wiki links]] become note links.
import { marked } from "marked";
import DOMPurify from "dompurify";

marked.setOptions({ gfm: true, breaks: false });

const WIKI = /\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g;

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

export function render(text: string): string {
  const body = text.replace(/^---\n[\s\S]*?\n---\n/, (fm) => "```yaml\n" + fm.slice(4, -4) + "\n```\n");
  const withLinks = body.replace(WIKI, (_, target: string, label?: string) =>
    `<a href="#" data-wiki="${escapeHtml(target.trim())}">${escapeHtml((label ?? target).trim())}</a>`);
  const html = marked.parse(withLinks, { async: false }) as string;
  return DOMPurify.sanitize(html, { ADD_ATTR: ["data-wiki", "target", "rel"] });
}

DOMPurify.addHook("afterSanitizeAttributes", (node) => {
  if (node.tagName === "INPUT") node.removeAttribute("disabled");  // task boxes: Notes flips the line on click
  if (node.tagName === "A" && node.getAttribute("href")?.match(/^https?:/)) {
    node.setAttribute("target", "_blank");
    node.setAttribute("rel", "noopener noreferrer");
  }
});
