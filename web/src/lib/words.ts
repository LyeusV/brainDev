// Markdown as plain words: to hand on to another app (outside) and to be read aloud (spoken). No DOM here: test/words.test.mts runs it.
import { marked } from "marked";

const FRONT = /^---\n[\s\S]*?\n---[ \t]*(?:\n|$)/;
const WIKI = /(!?)\[\[([^\]|#]+?)(?:#[^\]|]*)?\\?(?:\|([^\]]+))?\]\]/g;
type Kind = "outside" | "spoken";

function inline(tokens: any[], kind: Kind): string {
  return tokens.map((x) => {
    if (x.type === "br") return "\n";
    if (x.type === "html") return /^<br/i.test(x.raw) ? "\n" : "";
    if (x.type === "image") return kind === "outside" ? x.text : "";
    if (x.type === "checkbox") return "";  // its list item says it
    if (x.type === "link") {
      const said = x.tokens?.length ? inline(x.tokens, kind) : x.text, bare = said === x.href || x.href === "mailto:" + said || /^https?:\/\//i.test(said);
      if (kind === "spoken") return bare && /^https?:/i.test(x.href) ? x.href.replace(/^https?:\/\/(?:www\.)?([^/?#]*).*$/i, "$1") : said;
      return !bare && /^https?:/i.test(x.href) ? `${said} (${x.href})` : said;
    }
    if (x.type !== "codespan" && x.tokens?.length) return inline(x.tokens, kind);
    const text = String(x.text ?? x.raw ?? "");
    return x.type === "codespan" ? text : text.replace(WIKI, (_, mark: string, to: string, label?: string) => (mark ? "" : (label ?? to).trim()));
  }).join("");
}
function blocks(tokens: any[], kind: Kind): string[] {
  const out: string[] = [];
  for (const x of tokens) {
    if (x.type === "code") { if (kind === "outside") out.push(x.text); }
    else if (x.type === "list") {
      out.push(x.items.map((item: any, n: number) => {
        const text = blocks(item.tokens ?? [], kind).join("\n");
        if (kind === "spoken") return text;
        const mark = x.ordered ? `${(Number(x.start) || 1) + n}. ` : "- ";
        return mark + (item.task ? (item.checked ? "[x] " : "[ ] ") : "") + text.split("\n").join("\n" + " ".repeat(mark.length));
      }).join("\n"));
    } else if (x.type === "blockquote") out.push(blocks(x.tokens ?? [], kind).join("\n"));
    else if (x.type === "table") out.push([x.header, ...x.rows].map((row: any[]) => row.map((c) => inline(c.tokens ?? [], kind).trim()).filter((c) => c || kind === "outside").join(kind === "outside" ? " | " : ", ")).join("\n"));
    else if (x.type === "html") { const text = String(x.raw).replace(/<!--[\s\S]*?-->|<[^>]*>/g, "").trim(); if (text) out.push(text); }
    else if (x.type !== "space" && x.type !== "hr" && x.type !== "def" && x.type !== "checkbox") out.push(x.tokens?.length ? inline(x.tokens, kind) : inline([x], kind));
  }
  return out.filter((s) => s.trim());
}
const words = (text: string, kind: Kind): string => blocks(marked.lexer(text.replace(/\r\n/g, "\n").replace(FRONT, ""), { gfm: true, breaks: true }) as any[], kind).join("\n\n").trim();

/** For a message, a mail: no signs of Markdown, a link with its address, code as it is. */
export const outside = (text: string): string => words(text, "outside");

const PIECE = 240;  // characters: some browsers fall silent in the middle of a long one
/** What a voice says, in pieces of a sentence or two; code and pictures are left out. */
export function spoken(text: string): string[] {
  const out: string[] = [];
  for (const line of words(text, "spoken").replace(/[\p{Extended_Pictographic}\u200d\ufe0f]/gu, "").split("\n")) {
    const said = line.replace(/\s+/g, " ").trim();
    if (!/[\p{L}\p{N}]/u.test(said)) continue;
    let piece = "";
    for (const part of said.split(/(?<=[.!?…:;])\s+/u)) {
      for (const bit of part.length <= PIECE ? [part] : part.match(new RegExp(`.{1,${PIECE}}(?:\\s|$)|.{${PIECE}}`, "gu")) ?? []) {
        if (piece && piece.length + bit.length >= PIECE) { out.push(piece.trim()); piece = ""; }
        piece += (piece ? " " : "") + bit.trim();
      }
    }
    if (piece) out.push(piece);
  }
  return out;
}

const TR = /[çğıöşü]|(?<!\p{L})(?:ve|bir|bu|ne|da|de|için|ile|var|yok|olan)(?!\p{L})/giu, EN = /(?<!\p{L})(?:the|and|of|to|is|in|a|for|it|that|with|are|on)(?!\p{L})/giu;
/** The language it is written in, by its small words; other: when it cannot be told. */
export function languageOf(text: string, other: "tr" | "en"): "tr" | "en" {
  const some = text.slice(0, 4000), tr = some.match(TR)?.length ?? 0, en = some.match(EN)?.length ?? 0;
  return tr === en ? other : tr > en ? "tr" : "en";
}
