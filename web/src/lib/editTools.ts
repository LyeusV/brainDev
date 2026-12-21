// Markdown toolbar logic as pure functions: (doc, selection) -> Edit. No DOM, so node --test runs it.
// changes use positions of the old doc (sorted, no overlap); selection uses positions of the new doc.

export type Change = { from: number; to: number; insert: string };
export type Edit = { changes: Change[]; selection: { anchor: number; head: number } };
export type WrapTool = "bold" | "italic" | "strike" | "code" | "wiki";
export type LineTool = "h1" | "h2" | "h3" | "task" | "bullet" | "numbered" | "quote";
export type BlockTool = "codeBlock" | "table" | "rule";
export type ToolId = WrapTool | LineTool | BlockTool;
export type ToolOptions = { tableHead?: string };

export const WRAP_TOOLS: WrapTool[] = ["bold", "italic", "strike", "code", "wiki"];
export const LINE_TOOLS: LineTool[] = ["h1", "h2", "h3", "task", "bullet", "numbered", "quote"];
export const BLOCK_TOOLS: BlockTool[] = ["codeBlock", "table", "rule"];

const MARKS: Record<Exclude<WrapTool, "bold" | "italic">, [string, string]> = { strike: ["~~", "~~"], code: ["`", "`"], wiki: ["[[", "]]"] };

export function applyTool(id: ToolId, doc: string, from: number, to: number, opts: ToolOptions = {}): Edit {
  if (from > to) [from, to] = [to, from];
  if ((WRAP_TOOLS as string[]).includes(id) && from < to) {  // "hello " -> **hello** + " ": marks hug the words
    const s = doc.slice(from, to);
    if (s.trim()) { from += s.length - s.trimStart().length; to -= s.length - s.trimEnd().length; }
  }
  if (id === "bold" || id === "italic") return toggleStars(doc, from, to, id);
  if (id in MARKS) return toggleWrap(doc, from, to, ...MARKS[id as keyof typeof MARKS]);
  if (id === "codeBlock") return codeBlock(doc, from, to);
  if (id === "table") return table(doc, to, opts.tableHead ?? "Column");
  if (id === "rule") return rule(doc, to);
  return toggleLine(doc, from, to, id as LineTool);
}

/** The new doc text after an edit. */
export function applyEdit(doc: string, edit: Edit): string {
  let out = "", pos = 0;
  for (const c of edit.changes) { out += doc.slice(pos, c.from) + c.insert; pos = c.to; }
  return out + doc.slice(pos);
}

/** One minimal change from old to new text (used for the slash menu, which first removes "/word"). */
export function diffEdit(oldDoc: string, newDoc: string, anchor: number, head = anchor): Edit {
  let a = 0;
  while (a < oldDoc.length && a < newDoc.length && oldDoc[a] === newDoc[a]) a++;
  let b = 0;
  while (b < oldDoc.length - a && b < newDoc.length - a && oldDoc[oldDoc.length - 1 - b] === newDoc[newDoc.length - 1 - b]) b++;
  return { changes: [{ from: a, to: oldDoc.length - b, insert: newDoc.slice(a, newDoc.length - b) }], selection: { anchor, head } };
}

/** Slash menu: drop the typed "/word" in [from, to), then run the tool at that spot; one change. */
export function applySlash(id: ToolId, doc: string, from: number, to: number, opts: ToolOptions = {}): Edit {
  const base = doc.slice(0, from) + doc.slice(to);
  const edit = applyTool(id, base, from, from, opts);
  return diffEdit(doc, applyEdit(base, edit), edit.selection.anchor, edit.selection.head);
}

// ---- wraps

function lineBounds(doc: string, pos: number): [number, number] {
  const start = pos > 0 ? doc.lastIndexOf("\n", pos - 1) + 1 : 0;   // lastIndexOf(-1) looks at index 0
  const end = doc.indexOf("\n", pos);
  return [start, end < 0 ? doc.length : end];
}

function sel(anchor: number, head = anchor) { return { anchor, head }; }

/** strike, code, wiki: wrap, or unwrap when the selection or the span around the cursor already has the marks. */
export function toggleWrap(doc: string, from: number, to: number, open: string, close: string): Edit {
  const s = doc.slice(from, to);
  const unwrap = (a: number, b: number, anchor: number, head: number): Edit => ({   // marks at [a, a+open) and [b-close, b)
    changes: [{ from: a, to: a + open.length, insert: "" }, { from: b - close.length, to: b, insert: "" }], selection: sel(anchor, head) });
  if (from < to) {
    if (s.length >= open.length + close.length && s.startsWith(open) && s.endsWith(close))
      return unwrap(from, to, from, to - open.length - close.length);
    if (doc.slice(from - open.length, from) === open && doc.slice(to, to + close.length) === close && from >= open.length)
      return unwrap(from - open.length, to + close.length, from - open.length, to - open.length);
    return { changes: [{ from, to: from, insert: open }, { from: to, to, insert: close }], selection: sel(from + open.length, to + open.length) };
  }
  const span = spanAround(doc, from, open, close);
  if (span) return unwrap(span[0], span[1], from - open.length, from - open.length);
  return { changes: [{ from, to, insert: open + close }], selection: sel(from + open.length) };
}

// [start of open, end of close] of a span on the cursor's line that holds the cursor, or null.
function spanAround(doc: string, pos: number, open: string, close: string): [number, number] | null {
  const [ls, le] = lineBounds(doc, pos);
  const before = doc.slice(ls, pos), after = doc.slice(pos, le);
  const o = before.lastIndexOf(open);
  const c = after.indexOf(close);
  if (o < 0 || c < 0) return null;
  if (open === close) {
    if (count(before.slice(0, o), open) % 2 === 1) return null;   // that mark closes an earlier span
  } else if (before.slice(o + open.length).includes(close) || after.slice(0, c).includes(open)) return null;
  return [ls + o, pos + c + close.length];
}

function count(text: string, mark: string): number {
  let n = 0, i = text.indexOf(mark);
  while (i >= 0) { n++; i = text.indexOf(mark, i + mark.length); }
  return n;
}

const runBack = (doc: string, end: number, lo: number) => { let i = end; while (i > lo && doc[i - 1] === "*") i--; return end - i; };
const runFwd = (doc: string, start: number, hi: number) => { let i = start; while (i < hi && doc[i] === "*") i++; return i - start; };

/** bold and italic share "*": count the stars around the text (1 italic, 2 bold, 3 both) and flip one part. */
export function toggleStars(doc: string, from: number, to: number, kind: "bold" | "italic"): Edit {
  let a: number, b: number, inL: number, inR: number, outL: number, outR: number;   // content [a+inL, b-inR)
  let cursorOffset = -1;   // cursor inside the content, kept after the change
  if (from < to) {
    const s = doc.slice(from, to);
    if (/^\*+$/.test(s)) { inL = Math.floor(s.length / 2); inR = s.length - inL; }
    else { inL = runFwd(doc, from, to); inR = runBack(doc, to, from); }
    outL = runBack(doc, from, 0); outR = runFwd(doc, to, doc.length);
    a = from; b = to;
  } else {
    const span = starSpan(doc, from);
    if (!span) {
      const add = kind === "bold" ? "**" : "*";
      return { changes: [{ from, to, insert: add + add }], selection: sel(from + add.length) };
    }
    [a, b] = span; inL = inR = 0;
    outL = runBack(doc, a, 0); outR = runFwd(doc, b, doc.length);
    cursorOffset = from - a;
  }
  const left = outL + inL, right = inR + outR, k = Math.min(left, right);
  const bold = k >= 2, italic = k % 2 === 1;
  const m = (kind === "bold" ? !bold : bold) ? 2 : 0;
  const n = m + ((kind === "italic" ? !italic : italic) ? 1 : 0);
  const newL = left - k + n, newR = right - k + n;
  const start = a - outL, contentLen = (b - inR) - (a + inL);
  const changes = [{ from: start, to: a + inL, insert: "*".repeat(newL) }, { from: b - inR, to: b + outR, insert: "*".repeat(newR) }];
  const c0 = start + newL;
  return { changes: merge(changes), selection: cursorOffset >= 0 ? sel(c0 + cursorOffset) : sel(c0, c0 + contentLen) };
}

// Content [start, end) between the nearest star runs around the cursor on its line, or null.
function starSpan(doc: string, pos: number): [number, number] | null {
  const [ls, le] = lineBounds(doc, pos);
  let p = pos; while (p > ls && doc[p - 1] !== "*") p--;
  let q = pos; while (q < le && doc[q] !== "*") q++;
  if (p === ls || q === le) return null;            // no star run on one side
  if (p < q && (/\s/.test(doc[p]) || /\s/.test(doc[q - 1]))) return null;   // "a * b * c" is not emphasis
  return [p, q];                                     // p === q: empty pair **|**
}

function merge(changes: Change[]): Change[] {
  const out: Change[] = [];
  for (const c of changes) {
    const last = out[out.length - 1];
    if (last && last.to === c.from) { last.to = c.to; last.insert += c.insert; } else out.push({ ...c });
  }
  return out.filter((c) => c.from !== c.to || c.insert);
}

// ---- line starts

const LINE_MARK = /^(\s*)((?:[-*+]|\d+[.)]) \[[ xX]\] |[-*+] |\d+[.)] |#{1,6} |> )?/;
const KIND_OF: Record<LineTool, RegExp> = {
  h1: /^# $/, h2: /^## $/, h3: /^### $/, task: /\[[ xX]\] $/, bullet: /^[-*+] $/, numbered: /^\d+[.)] $/, quote: /^> $/,
};
const MARK_OF: Record<Exclude<LineTool, "numbered">, string> = { h1: "# ", h2: "## ", h3: "### ", task: "- [ ] ", bullet: "- ", quote: "> " };

type Line = { from: number; to: number; text: string };

function linesOf(doc: string, from: number, to: number): Line[] {
  if (to > from && doc[to - 1] === "\n") to--;   // a selection ending at a line start leaves that line out
  const out: Line[] = [];
  let [s, e] = lineBounds(doc, from);
  for (;;) {
    out.push({ from: s, to: e, text: doc.slice(s, e) });
    if (e >= to || e >= doc.length) break;
    s = e + 1; e = doc.indexOf("\n", s); if (e < 0) e = doc.length;
  }
  return out;
}

/** Headings, lists, tasks, quote: put the mark at the line start (replacing another), or remove it when it is the same. */
export function toggleLine(doc: string, from: number, to: number, kind: LineTool): Edit {
  let lines = linesOf(doc, from, to);
  const multi = lines.length > 1;
  if (multi) { const filled = lines.filter((l) => l.text.trim()); if (filled.length) lines = filled; }
  const parsed = lines.map((l) => { const m = l.text.match(LINE_MARK)!; return { line: l, indent: m[1], mark: m[2] ?? "" }; });
  const remove = parsed.every((p) => KIND_OF[kind].test(p.mark));
  let num = kind === "numbered" ? startNumber(doc, lines[0].from, parsed[0].indent) : 1;
  const changes: Change[] = [];
  for (const p of parsed) {
    const keepIndent = !kind.startsWith("h");
    const insert = remove ? (keepIndent ? p.indent : "") : (keepIndent ? p.indent : "") + (kind === "numbered" ? `${num++}. ` : MARK_OF[kind as keyof typeof MARK_OF]);
    const end = p.line.from + p.indent.length + p.mark.length;
    if (doc.slice(p.line.from, end) !== insert) changes.push({ from: p.line.from, to: end, insert });
  }
  const map = (pos: number) => mapPos(pos, changes);
  const last = lines[lines.length - 1];
  if (multi) return { changes, selection: sel(lines[0].from, map(last.to)) };
  if (from < to) return { changes, selection: sel(map(from), map(to)) };
  return { changes, selection: sel(map(last.to)) };
}

// Numbered lists go on from the line above: "3. x" above gives 4.
function startNumber(doc: string, lineFrom: number, indent: string): number {
  if (lineFrom === 0) return 1;
  const [s] = lineBounds(doc, lineFrom - 1);
  const m = doc.slice(s, lineFrom - 1).match(/^(\s*)(\d+)[.)] /);
  return m && m[1] === indent ? Number(m[2]) + 1 : 1;
}

/** Where pos lands after changes (old positions, sorted). A position inside a replaced range goes to its end. */
export function mapPos(pos: number, changes: Change[]): number {
  let delta = 0;
  for (const c of changes) {
    if (c.from > pos) break;
    if (c.to > pos) return c.from + delta + c.insert.length;
    delta += c.insert.length - (c.to - c.from);
  }
  return pos + delta;
}

// ---- blocks

/** Fenced code block: wraps the selected lines, or an empty block with the cursor inside. */
function codeBlock(doc: string, from: number, to: number): Edit {
  if (from < to) {
    const lines = linesOf(doc, from, to);
    const s = lines[0].from, e = lines[lines.length - 1].to;
    return { changes: [{ from: s, to: s, insert: "```\n" }, { from: e, to: e, insert: "\n```" }], selection: sel(s + 4, e + 4) };
  }
  const [ls, le] = lineBounds(doc, to);
  if (!doc.slice(ls, le).trim()) return { changes: [{ from: ls, to: le, insert: "```\n\n```" }], selection: sel(ls + 4) };
  return { changes: [{ from: le, to: le, insert: "\n```\n\n```" }], selection: sel(le + 5) };
}

/** 2x2 table on its own lines; the first header cell is selected. */
function table(doc: string, pos: number, head: string): Edit {
  const [ls, le] = lineBounds(doc, pos);
  const body = `| ${head} | ${head} |\n| --- | --- |\n|  |  |\n|  |  |`;
  const empty = !doc.slice(ls, le).trim();
  const lead = empty ? "" : "\n\n";
  const nextFilled = le < doc.length && doc.slice(le + 1, lineBounds(doc, le + 1)[1]).trim() !== "";
  const insert = lead + body + (nextFilled ? "\n" : "");
  const at = empty ? ls : le;
  const cell = at + lead.length + 2;
  return { changes: [{ from: at, to: le, insert }], selection: sel(cell, cell + head.length) };
}

/** Divider on its own line (a blank line before, so text above does not turn into a heading); cursor on the next line. */
function rule(doc: string, pos: number): Edit {
  const [ls, le] = lineBounds(doc, pos);
  if (!doc.slice(ls, le).trim()) {  // empty line: still a blank line between it and text above
    const above = ls > 0 && doc.slice(lineBounds(doc, ls - 1)[0], ls - 1).trim() !== "";
    const insert = (above ? "\n" : "") + "---\n";
    return { changes: [{ from: ls, to: le, insert }], selection: sel(ls + insert.length) };
  }
  return { changes: [{ from: le, to: le, insert: "\n\n---\n" }], selection: sel(le + 6) };
}
