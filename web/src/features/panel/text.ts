// How a panel is written (runtime/panel/text.py explains it): read and changed here the same way as there, so the screen works without
// a connection. Both are tested with test/panelCases.json. A tick: overlay().
export type Row = { line: string; key: string; at: number; text?: string; time?: string; end?: string; date?: string; more?: string[]; cells?: string[] };
export type Section = { heading: string; title: string; days: number[] | null; rows: Row[]; columns: string[] };
export type Parsed = { type: string; title: string; remind: number | null; order: number; sections: Section[] };

const NAMES = ["monday mon pazartesi pzt pts", "tuesday tue tues sali sal", "wednesday wed carsamba car crs", "thursday thu thur thurs persembe per prs",
  "friday fri cuma cum", "saturday sat cumartesi cmt cts", "sunday sun pazar paz pzr"];
const DAYS = new Map(NAMES.flatMap((names, n) => names.split(" ").map((x) => [x, n] as [string, number])));
const ALL = [0, 1, 2, 3, 4, 5, 6], WORK = [0, 1, 2, 3, 4], REST = [5, 6];
const MANY: Record<string, number[]> = { "every day": ALL, daily: ALL, "her gun": ALL, weekdays: WORK, weekday: WORK, "hafta ici": WORK, weekend: REST, weekends: REST, "hafta sonu": REST };
const HEAD = /^#{2,6}\s+(.*?)\s*#*\s*$/, ITEM = /^\s{0,1}[-*+]\s+(?:\[[ xX]\]\s+)?(\S.*?)\s*$/;
const TIME = /^(\d{1,2})[:.](\d{2})(?:\s*[-–]\s*(\d{1,2})[:.](\d{2}))?(?:\s+|$)(.*)$/;
const DATE = /^(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})\.(\d{1,2})\.(\d{4}))(?:\s+|$)(.*)$/;
const RULE = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/, FENCE = /^\s*(```|~~~)/;

const plain = (text: string) => text.replace(/[İI]/g, "i").toLowerCase().replace(/ı/g, "i").normalize("NFD").replace(/\p{M}/gu, "");

export function daysOf(heading: string): [number[] | null, string] {
  const word = (at: number) => { const re = /\s*([-–,+&/]|\p{L}+)/uy; re.lastIndex = at; const m = re.exec(heading); return m && { text: m[1], end: re.lastIndex }; };
  const found = new Set<number>();
  let at = 0, span = false, last: number | null = null;
  for (let m = word(at); m; m = word(at)) {
    const now = plain(m.text), two = word(m.end);
    if ("-–".includes(m.text)) { if (last === null) break; span = true; at = m.end; continue; }
    if (",+&/".includes(m.text) || now === "and" || now === "ve") {
      if (last === null || !two || !DAYS.has(plain(two.text))) break;
      at = m.end; continue;
    }
    const both = two ? `${now} ${plain(two.text)}` : "";
    if (DAYS.has(now)) {
      const day = DAYS.get(now)!;
      if (span) for (let n = 0; n <= (day - last! + 7) % 7; n++) found.add((last! + n) % 7); else found.add(day);
      last = day; at = m.end;
    } else if (Object.hasOwn(MANY, both) || Object.hasOwn(MANY, now)) {
      const days = MANY[both] ?? MANY[now];
      days.forEach((d) => found.add(d));
      last = Math.max(...found); at = MANY[both] ? two!.end : m.end;
    } else break;
    span = false;
  }
  if (!found.size) return [null, heading.trim()];
  return [[...found].sort(), heading.slice(at).replace(/^[\s:·|(–-]+|\)\s*$/g, "").trim()];
}

function front(text: string): [Record<string, string>, number] {
  const lines = text.split("\n");
  if (lines[0].trim() !== "---") return [{}, 0];
  const end = lines.findIndex((x, n) => n > 0 && x.trim() === "---");
  if (end < 0) return [{}, 0];
  const pairs = lines.slice(1, end).filter((x) => x.includes(":")).map((x) => [x.slice(0, x.indexOf(":")).trim().toLowerCase(), x.slice(x.indexOf(":") + 1).trim().replace(/^(["'])(.*)\1$/, "$2")]);
  return [Object.fromEntries(pairs), end + 1];
}
const clock = (h: string, m: string) => (+h < 24 && +m < 60 ? `${h.padStart(2, "0")}:${m}` : "");
export function cells(line: string): string[] {
  line = line.trim().replace(/^\|/, "");
  if (line.endsWith("|") && !line.endsWith("\\|")) line = line.slice(0, -1);
  return line.split(/(?<!\\)\|/).map((c) => c.replace(/\\\|/g, "|").trim());
}
export const tableLine = (all: string[]): string => `| ${all.map((c) => c.replace(/\s+/g, " ").trim().replace(/\|/g, "\\|")).join(" | ")} |`;

export function row(line: string, text: string): Row {
  const out: Row = { line, key: text.split(/\s+/).filter(Boolean).join(" "), at: 0, text, time: "", end: "", date: "", more: [] };
  const d = DATE.exec(text);
  if (d) {
    const [y, mo, day] = d[1] ? [d[1], d[2], d[3]] : [d[6], d[5], d[4]];
    if (+mo >= 1 && +mo <= 12 && +day >= 1 && +day <= 31) { out.date = `${y}-${mo.padStart(2, "0")}-${day.padStart(2, "0")}`; out.text = d[7]; }
  }
  const t = TIME.exec(out.text!), at = t ? clock(t[1], t[2]) : "";
  if (t && at) Object.assign(out, { time: at, end: t[3] ? clock(t[3], t[4]) : "", text: t[5] });
  return out;
}

export function parse(text: string): Parsed {
  const [head, at] = front(text), lines = text.split("\n"), same = new Map<string, number>();
  const sections: Section[] = [{ heading: "", title: "", days: null, rows: [], columns: [] }];
  let title = "", fence = false;
  const nth = (line: string) => { const n = same.get(line) ?? 0; same.set(line, n + 1); return n; };
  lines.slice(0, at).forEach((x) => nth(x.trimEnd()));
  for (let n = at; n < lines.length; n++) {
    const line = lines[n], now = sections[sections.length - 1], which = nth(line.trimEnd());
    if (FENCE.test(line)) { fence = !fence; continue; }
    if (fence) continue;
    const h = HEAD.exec(line), item = ITEM.exec(line);
    if (line.startsWith("# ") && !title) title = line.slice(2).trim();
    else if (h) { const [days, name] = daysOf(h[1]); sections.push({ heading: line.trim(), title: name, days, rows: [], columns: [] }); }
    else if (line.trim().startsWith("|") && !RULE.test(line)) {
      const all = cells(line);
      if (n + 1 < lines.length && RULE.test(lines[n + 1]) && lines[n + 1].includes("|")) now.columns = all;
      else now.rows.push({ line: line.trimEnd(), key: all.find((c) => c) ?? "", at: which, cells: all });
    } else if (item) now.rows.push({ ...row(line.trimEnd(), item[1]), at: which });
    else if (line.trim() && /^[ \t]/.test(line) && now.rows[now.rows.length - 1]?.more) now.rows[now.rows.length - 1].more!.push(line.trim());
  }
  const num = (x: string | undefined) => (/^\d+$/.test(x ?? "") ? +x! : null), remind = num(head.remind);
  return { type: (head.type ?? "").toLowerCase(), title, remind: remind !== null && remind <= 1440 ? remind : null, order: num(head.order) ?? 999, sections };
}

/** The list rows of a day (0 Monday), by time, those without a time last. The same time twice: the row that is for fewer days counts. */
export function rowsOn(sections: Section[], weekday: number): (Row & { heading: string })[] {
  const found = sections.filter((s) => !s.days || s.days.includes(weekday)).flatMap((s) => s.rows.filter((r) => r.text !== undefined).map((r) => ({ many: s.days?.length ?? 7, r: { ...r, heading: s.heading } })));
  const least = new Map<string, number>();
  for (const { many, r } of found) if (r.time) least.set(r.time, Math.min(many, least.get(r.time) ?? 9));
  const by = (r: Row) => r.time || "99";
  return found.filter(({ many, r }) => !r.time || many === least.get(r.time)).map(({ r }) => r).sort((a, b) => (by(a) < by(b) ? -1 : by(a) > by(b) ? 1 : 0));
}

// ---- changing ----
export type Op = { do: "edit"; line: string; at: number; text: string } | { do: "add"; heading: string; text: string; columns?: string }
  | { do: "move"; line: string; at: number; heading: string; text: string; columns?: string } | { do: "front"; key: string; value: string };

/** The note after the change; null: the line is not there any more. */
export function apply(text: string, op: Op): string | null {
  const [, begin] = front(text);
  let lines = text.split("\n"), added = op.do === "front" ? "" : op.text;
  if (op.do === "front") {
    if (!begin) return op.value ? `---\n${op.key}: ${op.value}\n---\n${text}` : text;
    const kept = lines.slice(1, begin - 1).filter((x) => x.split(":")[0].trim().toLowerCase() !== op.key);
    return [lines[0], ...kept, ...(op.value ? [`${op.key}: ${op.value}`] : []), ...lines.slice(begin - 1)].join("\n");
  }
  if (op.do === "edit" || op.do === "move") {
    const n = lines.map((x, i) => (x.trimEnd() === op.line ? i : -1)).filter((i) => i >= 0)[op.at];
    if (n === undefined) return null;
    if (op.text && op.do === "edit") { lines[n] = op.text; return lines.join("\n"); }
    let end = n + 1;
    if (!op.line.trimStart().startsWith("|")) while (end < lines.length && lines[end].trim() && /^[ \t]/.test(lines[end])) end++;
    added = [op.text, ...lines.slice(n + 1, end)].join("\n");
    lines = [...lines.slice(0, n), ...lines.slice(end)];
    if (op.do === "edit") return lines.join("\n");
  }
  let inside = false;
  const code = lines.map((x) => { const mark = FENCE.test(x), now = inside || mark; if (mark) inside = !inside; return now; });
  const heads = lines.map((x, n) => (n >= begin && !code[n] && HEAD.test(x) ? n : -1)).filter((n) => n >= 0);
  let start: number;
  if (op.heading) {
    const found = heads.find((n) => lines[n].trim() === op.heading);
    if (found === undefined) return `${lines.join("\n").replace(/\n+$/, "")}\n\n${op.heading}\n${op.columns ? op.columns + "\n" : ""}${added}\n`;
    start = found;
  } else { start = lines.findIndex((x, n) => n >= begin && x.startsWith("# ")); if (start < 0) start = begin - 1; }
  const end = heads.find((n) => n > start) ?? lines.length;
  let last = -1, keep = start;
  for (let n = start + 1; n < end; n++) {
    if (lines[n].trim()) keep = n;
    if (!code[n]) if (lines[n].trim().startsWith("|") || ITEM.test(lines[n]) || (last >= 0 && last === n - 1 && /^[ \t]/.test(lines[n]) && lines[n].trim())) last = n;
  }
  const fresh = [...(op.columns && !lines.slice(start + 1, end).some((x) => x.trim().startsWith("|")) ? op.columns.split("\n") : []), added];
  if (last >= 0) return [...lines.slice(0, last + 1), ...fresh, ...lines.slice(last + 1)].join("\n");
  keep++;
  const gap = keep > start + 1 || (!op.heading && start >= begin) ? [""] : [], rest = lines.slice(keep);
  return [...lines.slice(0, keep), ...gap, ...fresh, ...(rest.length && rest[0].trim() ? ["", ...rest] : rest)].join("\n");
}

/** What waits to be sent, on the server's answer (lib/overlay.ts). */
export function overlay(data: any, ops: { action?: string; body?: any; refused?: string }[]): any {
  const panels = data.panels.map((p: any) => ({ ...p, done: { ...p.done } }));
  let gone: string[] = [];
  for (const { action, body: b, refused } of ops) {
    if (refused) continue;
    const p = panels.find((x: any) => (action === "tick" ? x.name === b.name : x.path === b.path));
    if (!p) continue;
    p.waits = true;
    if (action === "tick") { const was = (p.done[b.day] ?? []).filter((k: string) => k !== b.key); p.done[b.day] = b.on ? [...was, b.key] : was; }
    else if (action === "edit") p.text = apply(p.text, b) ?? p.text;
    else if (action === "trash") gone = [...gone, b.path];
  }
  return { ...data, panels: panels.filter((p: any) => !gone.includes(p.path)) };
}

/** The heading for rows of these days: one that is there already, else a new one ("" for every day). short: the days' names, Monday first. */
export function headingFor(sections: Section[], days: number[], short: string[]): string {
  const all = days.length === 0 || days.length === 7, same = sections.find((s) => s.days && s.days.join() === days.join());
  return all ? "" : same?.heading ?? `## ${days.map((d) => short[d]).join(" ")}`;
}
export const listLine = (r: { date?: string; time?: string; end?: string; text: string }): string =>
  "- " + [r.date, r.time && r.time + (r.end ? `-${r.end}` : ""), r.text.replace(/\s+/g, " ").trim()].filter(Boolean).join(" ");

// ---- days ----
const at = (day: string) => new Date(day + "T00:00:00Z");
export const weekdayOf = (day: string): number => (at(day).getUTCDay() + 6) % 7;
export function shift(day: string, n: number): string { const d = at(day); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
export const daysUntil = (day: string, today: string): number => Math.round((+at(day) - +at(today)) / 86400_000);
/** The row that counts now ("HH:MM"): the last one that has begun, unless its end is over. -1: none. */
export function currentRow(rows: Row[], now: string): number {
  let found = -1;
  rows.forEach((r, n) => { if (r.time && r.time <= now) found = n; });
  return found >= 0 && rows[found].end && rows[found].end! > rows[found].time! && rows[found].end! <= now ? -1 : found;
}
