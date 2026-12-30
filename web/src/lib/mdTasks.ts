// Task boxes of a note: which source line each drawn box belongs to. No DOM here (tested with node --test).
import { marked } from "marked";

const CODE = /(^[ \t>]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:`{3,}(?=[^`\n]*\n)|~{3,})[^\n]*\n[\s\S]*?^[ \t>]*(?:`{3,}|~{3,})[ \t]*$|`[^`\n]*`)/m;  // one capture group: split keeps it
const PICTURE = /!\[\[([^\]|#]+?\.(?:png|jpe?g|gif|webp|bmp|avif|mp4|m4v|mov|webm|3gp|mp3|m4a|aac|wav|ogg|opus|flac))\\?(?:\|([^\]]*))?\]\]/gi;  // ![[picture.png]], ![[picture.png|300]], ![[film.mp4]]: as in Obsidian
const WIKI = /(!?)\[\[([^\]|#]+?)(?:#([^\]|]*?))?\\?(?:\|([^\]]+))?\]\]/g;
const VIDEO = /\.(mp4|m4v|mov|webm|3gp)$/i, AUDIO = /\.(mp3|m4a|aac|wav|ogg|opus|flac)$/i;
const SHOWN = /\.(png|jpe?g|gif|webp|bmp|avif|pdf)$/i;  // files the browser opens as they are (web/panels/files.py SHOWN, MEDIA)

/** What a file is drawn as; "" for any other than a picture, video or sound. */
export const mediaOf = (name: string): "image" | "video" | "audio" | "" =>
  (VIDEO.test(name) ? "video" : AUDIO.test(name) ? "audio" : SHOWN.test(name) && !/\.pdf$/i.test(name) ? "image" : "");

/** The address of a file that opens as it is ("" for any other): name as in [[name]], from: the note it stands in.
 *  part: what stood behind the # (page=3 of a PDF). */
export function fileUrl(name: string, from: string, part = ""): string {
  if (!SHOWN.test(name) && !mediaOf(name)) return "";
  return "/api/files/raw?" + new URLSearchParams({ name, from }) + (/^page=\d+$/.test(part) ? "#" + part : "");
}

function escapeHtml(s: string): string {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}

// The text marked sees: frontmatter as a yaml code block (same line count: line numbers stay the note's), [[links]] as anchors (no new lines).
// front false: a note's page (pageOf), whose frontmatter is gone; a `---` at its top is a line.
export function prepare(text: string, front = true): string {
  const body = front ? text.replace(/^---\n[\s\S]*?\n---\n/, (fm) => "```yaml\n" + fm.slice(4, -4) + "```\n") : text;
  // links only outside code (fences and `inline`): there they stay as written
  return body.split(CODE).map((part, i) => (i % 2 ? part : part.replace(PICTURE, (_, target: string, size?: string) =>
    `![${target.trim().replace(/[\\[\]]/g, "")}${size ? "\\|" + size.trim() : ""}](${encodeURIComponent(target.trim()).replace(/[()]/g, (c) => (c === "(" ? "%28" : "%29"))})`).replace(WIKI, (_, mark: string, target: string, part?: string, label?: string) =>  // ![[file.pdf]]: a link too
    `${SHOWN.test(target.trim()) ? "" : mark}<a href="#" data-wiki="${escapeHtml(target.trim())}"${part?.startsWith("page=") ? ` data-part="${escapeHtml(part)}"` : ""}>${escapeHtml((label ?? target).trim())}</a>`))).join("");
}

const TASK = /^(\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+\[)([ xX])(\])/;

// Line numbers of the task items, in the order their boxes are drawn (n-th box = n-th entry). Counted by line ends: marked
// changes tabs and indentation in what it hands on, never the number of lines.
export function taskLines(text: string, front = true): number[] {
  const out: number[] = [], source = prepare(text, front), lines = source.split("\n");
  const ends = (raw: string) => raw.split("\n").length - 1;
  // Its own line, looked at: a list that goes on under a quote without its `>` is counted short by marked.
  const lineOf = (item: any, at: number) => {
    const first = item.text.split("\n")[0].trim(), fits = (n: number) => TASK.test(lines[n] ?? "") && lines[n].trimEnd().endsWith(first);
    if (fits(at)) return at;
    for (let n = Math.max(0, ...out.map((x) => x + 1)); n < lines.length; n++) if (fits(n)) return n;
    return -1;  // not found: a click ticks nothing
  };
  const walk = (tokens: any[], line: number) => {
    for (const tok of tokens) {
      let at = line;
      if (tok.type === "list") for (const item of tok.items) {
        if (item.task) out.push(lineOf(item, at));
        walk(item.tokens ?? [], at);
        at += ends(item.raw);
      } else if (tok.type === "blockquote") walk(tok.tokens ?? [], at);
      line += ends(tok.raw);
    }
  };
  walk(marked.lexer(source) as any[], 0);
  return out;
}

/** Only a box marked draws for a `- [ ]` line counts; one written as HTML in a note is no task. */
marked.use({ renderer: { checkbox: ({ checked }) => `<input type="checkbox" data-task="1"${checked ? " checked" : ""}> `,
  image: ({ href, text }) => {  // a video or sound as a picture is written: its player (markdown.ts gives it the address)
    const kind = mediaOf(href.replace(/[?#].*$/, ""));
    return kind === "video" || kind === "audio" ? `<${kind} src="${escapeHtml(href)}" title="${escapeHtml(text.replace(/\\\|/g, "|"))}"></${kind}>` : false;
  } } });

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

/** The text of a captured file's card with its picture, video or sound: cards made before 0.31.0 name it only in the frontmatter (file:). */
export function withPicture(body: string, file: string): string {
  return mediaOf(file) && !body.includes(`![[${file}`) ? `${body.trimEnd()}\n\n![[${file}]]\n` : body;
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
