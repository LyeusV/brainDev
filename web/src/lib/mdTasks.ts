// Task boxes of a note: which source line each drawn box belongs to. No DOM here (tested with node --test).
import { marked } from "marked";

const CODE = /(^(?:`{3,}|~{3,})[^\n]*\n[\s\S]*?^(?:`{3,}|~{3,})[ \t]*$|`[^`\n]*`)/m;  // one capture group: split keeps it
const PICTURE = /!\[\[([^\]|#]+?\.(?:png|jpe?g|gif|webp|bmp|avif))\\?(?:\|([^\]]*))?\]\]/gi;  // ![[picture.png]], ![[picture.png|300]]: as in Obsidian
const WIKI = /\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|([^\]]+))?\]\]/g;

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

// The text marked sees: frontmatter as a yaml code block (same line count: line numbers stay the note's), [[links]] as anchors (no new lines).
export function prepare(text: string): string {
  const body = text.replace(/^---\n[\s\S]*?\n---\n/, (fm) => "```yaml\n" + fm.slice(4, -4) + "```\n");
  // links only outside code (fences and `inline`): there they stay as written
  return body.split(CODE).map((part, i) => (i % 2 ? part : part.replace(PICTURE, (_, target: string, size?: string) =>
    `![${target.trim().replace(/[\\[\]]/g, "")}${size ? "\\|" + size.trim() : ""}](${encodeURIComponent(target.trim()).replace(/[()]/g, (c) => (c === "(" ? "%28" : "%29"))})`).replace(WIKI, (_, target: string, label?: string) =>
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

/** Only a box marked draws for a `- [ ]` line counts; one written as HTML in a note is no task. */
marked.use({ renderer: { checkbox: ({ checked }) => `<input type="checkbox" data-task="1"${checked ? " checked" : ""}> ` } });

const TASK = /^(\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])/;
export function flipTask(line: string): string {
  return line.replace(TASK, (_, a, x, b) => a + (x === " " ? "x" : " ") + b);
}

// --- the note as a page: its file name stands above the text, so the text is drawn without
// frontmatter and without a heading that only repeats the name ---
const FRONT = /^---\n([\s\S]*?)\n---[ \t]*(?:\n|$)/;
const squash = (s: string) => s.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

function parts(text: string): { front: string; blank: string; first: string; rest: string } {
  const front = text.match(FRONT)?.[0] ?? "";
  const [, blank, first, rest] = text.slice(front.length).match(/^((?:[ \t]*\n)*)([^\n]*\n?)([\s\S]*)$/)!;
  return { front, blank, first, rest };
}

/** props: the frontmatter's `key: value` lines that have a value. body: the text to draw. heading: the first line was
 *  only the name again (`# try Mobile` in tryMobile, `# 2026-12-22` in plan-2026-12-22) and is not in the body. */
export function pageOf(text: string, title: string): { props: [string, string][]; body: string; heading: boolean } {
  const p = parts(text);
  const props = (p.front.match(FRONT)?.[1] ?? "").split("\n").map((l) => l.match(/^([\w-]+):[ \t]*(.+?)[ \t]*$/))
    .filter((m): m is RegExpMatchArray => !!m && m[1] !== "title").map((m): [string, string] => [m[1], m[2].replace(/^(["'])(.*)\1$/, "$2")]);
  const h = p.first.match(/^#[ \t]+(.+?)\s*$/)?.[1] ?? "";
  const heading = !!h && (squash(h) === squash(title) || (/^\d{4}-\d{2}-\d{2}$/.test(h) && title.endsWith(h)));
  return { props, body: heading ? p.rest : p.blank + p.first + p.rest, heading };
}

/** Markdown closes up empty lines; here every empty line after the first between two blocks is drawn, as written. */
export function keepGaps(tokens: any): any {
  const out: any[] = [];
  let ends = 0;  // line ends since the last block's text
  for (const tok of tokens) {
    if (tok.type === "space") { ends += tok.raw.split("\n").length - 1; continue; }
    if (out.length) for (let n = ends + (tok.raw.match(/^(?:[ \t]*\n)*/)![0].split("\n").length - 1); n > 2; n--)
      out.push({ type: "html", block: true, pre: false, raw: "", text: '<p class="gap"><br></p>\n' });
    out.push(tok);
    ends = tok.raw.match(/(?:[ \t]*\n[ \t]*)*$/)![0].split("\n").length - 1;
  }
  return Object.assign(out, { links: tokens.links });
}
