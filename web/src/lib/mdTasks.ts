// Task boxes of a note: which source line each drawn box belongs to. No DOM here (tested with node --test).
import { marked } from "marked";

const CODE = /(^(?:`{3,}|~{3,})[^\n]*\n[\s\S]*?^(?:`{3,}|~{3,})[ \t]*$|`[^`\n]*`)/m;  // one capture group: split keeps it
const WIKI = /\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g;

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

// The text marked sees: frontmatter as a yaml code block (same line count: line numbers stay the note's), [[links]] as anchors (no new lines).
export function prepare(text: string): string {
  const body = text.replace(/^---\n[\s\S]*?\n---\n/, (fm) => "```yaml\n" + fm.slice(4, -4) + "```\n");
  // links only outside code (fences and `inline`): there they stay as written
  return body.split(CODE).map((part, i) => (i % 2 ? part : part.replace(WIKI, (_, target: string, label?: string) =>
    `<a href="#" data-wiki="${escapeHtml(target.trim())}">${escapeHtml((label ?? target).trim())}</a>`))).join("");
}

// Line numbers of the task items, in the order their boxes are drawn (n-th box = n-th entry).
export function taskLines(text: string): number[] {
  const source = prepare(text);
  const out: number[] = [];
  let at = 0;  // where the previous token ended: each item is searched from there, so equal lines cannot mix up
  const walk = (tokens: any[], base: number) => {
    let pos = base;
    for (const tok of tokens) {
      const start = source.indexOf(tok.raw, pos);
      const here = start < 0 ? pos : start;
      if (tok.type === "list") {
        let itemPos = here;
        for (const item of tok.items) {
          const s = source.indexOf(item.raw, itemPos);
          const itemAt = s < 0 ? itemPos : s;
          if (item.task) out.push(source.slice(0, itemAt).split("\n").length - 1);
          walk(item.tokens ?? [], itemAt);
          itemPos = itemAt + item.raw.length;
        }
      } else if (tok.tokens && tok.type !== "paragraph" && tok.type !== "text") {
        walk(tok.tokens, here);
      }
      pos = here + (tok.raw?.length ?? 0);
    }
    at = pos;
  };
  walk(marked.lexer(source) as any[], at);
  return out;
}

const TASK = /^(\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])/;
export function flipTask(line: string): string {
  return line.replace(TASK, (_, a, x, b) => a + (x === " " ? "x" : " ") + b);
}
