// How a panel is written (runtime/panel/text.py explains it): read and changed here the same way as there, so the screen works without
// a connection. Both are tested with test/panelCases.json. A tick: overlay().
// from, at, of: which line it is: of the `of` same ones under the heading `from` the one at `at`.
export type Row = { line: string; key: string; from: string; at: number; of: number; text?: string; time?: string; end?: string; date?: string; more?: string[]; cells?: string[] };
export type Section = { heading: string; title: string; days: number[] | null; rows: Row[]; columns: string[] };
export type Parsed = { type: string; title: string; remind: number | null; order: number; sections: Section[] };

const NAMES = ["monday mon pazartesi pzt pts", "tuesday tue tues sali sal", "wednesday wed carsamba car crs", "thursday thu thur thurs persembe per prs",
  "friday fri cuma cum", "saturday sat cumartesi cmt cts", "sunday sun pazar paz pzr"];
const DAYS = new Map(NAMES.flatMap((names, n) => names.split(" ").map((x) => [x, n] as [string, number])));
const ALL = [0, 1, 2, 3, 4, 5, 6], WORK = [0, 1, 2, 3, 4], REST = [5, 6];
const MANY: Record<string, number[]> = { "every day": ALL, daily: ALL, "her gun": ALL, weekdays: WORK, weekday: WORK, "hafta ici": WORK, weekend: REST, weekends: REST, "hafta sonu": REST };
// For a line without the spaces at its end; none of them may try the same letters again and again.
const HEAD = /^#{2,6}(?=\s)/, ITEM = /^ ?[-*+]\s+(?:\[[ xX]\]\s+)?(\S.*)$/;
const TIME = /^(\d{1,2})[:.](\d{2})(?:\s*[-–]\s*(\d{1,2})[:.](\d{2}))?(?:\s+|$)(.*)$/;
const DATE = /^(?:(\d{4})-(\d{1,2})-(\d{1,2})|(\d{1,2})\.(\d{1,2})\.(\d{4}))(?:\s+|$)(.*)$/;
const FENCE = /^\s*(```|~~~)/;
/** What a `## ` line says; null: it is none. */
function headingOf(line: string): string | null {
  line = line.trimEnd();
  const m = HEAD.exec(line);
  if (!m) return null;
  const text = line.slice(m[0].length).trim();
  let end = text.length;
  while (end && text[end - 1] === "#") end--;
  return text.slice(0, end).trimEnd();
}
/** The line under a table's head. */
const isRule = (line: string): boolean => line.includes("-") && line.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").every((c) => /^:?-+:?$/.test(c.trim()));
/** Indented text: it belongs to the row right above it. */
const isUnder = (line: string): boolean => /^[ \t]/.test(line) && !!line.trim() && !ITEM.test(line.trimEnd());

const plain = (text: string) => text.replace(/[İI]/g, "i").toLowerCase().replace(/ı/g, "i").normalize("NFD").replace(/\p{M}/gu, "");

export function daysOf(heading: string): [number[] | null, string] {
  const word = (at: number) => { const re = /\s*([-–,+&/]|\p{L}+)/uy; re.lastIndex = at; const m = re.exec(heading); return m && { text: m[1], end: re.lastIndex }; };
  const found = new Set<number>();
  let at = 0, span = false, last: number | null = null, name = "";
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
    span = false; name = now;
  }
  if (!found.size || (name.length < 4 && /^\s*\p{L}/u.test(heading.slice(at)))) return [null, heading.trim()];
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
const clock = (h: string, m: string) => (+h < 24 && +m < 60 ? `${h.padStart(2, "0")}:${m}` : +h === 24 && m === "00" ? "00:00" : "");
export function cells(line: string): string[] {
  line = line.trim().replace(/^\|/, "");
  if (line.endsWith("|") && !line.endsWith("\\|")) line = line.slice(0, -1);
  return line.split(/(?<!\\)\|/).map((c) => c.replace(/\\\|/g, "|").trim());
}
export const tableLine = (all: string[]): string => `| ${all.map((c) => c.replace(/\s+/g, " ").trim().replace(/\|/g, "\\|")).join(" | ")} |`;

const squeeze = (text: string) => text.split(/\s+/).filter(Boolean).join(" ");
export function row(line: string, text: string): Row {
  const out: Row = { line, key: squeeze(text), from: "", at: 0, of: 1, text, time: "", end: "", date: "", more: [] };
  const d = DATE.exec(text);
  if (d) {
    const [y, mo, day] = d[1] ? [d[1], d[2], d[3]] : [d[6], d[5], d[4]];
    const real = new Date(Date.UTC(+y, +mo - 1, +day));
    if (+y >= 1000 && real.getUTCMonth() === +mo - 1 && real.getUTCDate() === +day) { out.date = `${y}-${mo.padStart(2, "0")}-${day.padStart(2, "0")}`; out.text = d[7]; }
  }
  const t = TIME.exec(out.text!), at = t ? clock(t[1], t[2]) : "";
  if (t && at && (!t[3] || clock(t[3], t[4]))) Object.assign(out, { time: at, end: t[3] ? clock(t[3], t[4]) : "", text: t[5] });
  return out;
}

export function parse(text: string): Parsed {
  const [head, begin] = front(text), lines = text.split("\n"), same = new Map<string, number>();
  const sections: Section[] = [{ heading: "", title: "", days: null, rows: [], columns: [] }];
  let title = "", fence = false, last = -1, headAt = -1;  // last: the line of the row above, with what is under it
  for (let n = begin; n < lines.length; n++) {
    const line = lines[n].trimEnd();
    let now = sections[sections.length - 1];
    if (FENCE.test(line)) { fence = !fence; continue; }
    if (fence) continue;
    const h = headingOf(line), item = ITEM.exec(line);
    if (h !== null) { const [days, name] = daysOf(h); sections.push({ heading: line, title: name, days, rows: [], columns: [] }); continue; }
    const id = `${now.heading}\n${line}`, at = same.get(id) ?? 0, place = { from: now.heading, at };
    same.set(id, at + 1);
    if (line.startsWith("# ") && !title) title = line.slice(2).trim();
    else if (line.trimStart().startsWith("|")) {
      const all = cells(line), first = !(n > begin && lines[n - 1].trimStart().startsWith("|"));
      if (isRule(line) && (first || headAt === n - 1)) continue;
      if (first && n + 1 < lines.length && isRule(lines[n + 1]) && lines[n + 1].includes("|")) {  // a second table under the same heading: a section of its own
        if (now.columns.length || now.rows.some((r) => r.cells)) sections.push((now = { ...now, title: "", rows: [], columns: [] }));
        now.columns = all; headAt = n;
      } else now.rows.push({ line, key: squeeze(all.find((c) => c) ?? ""), ...place, of: 1, cells: all });
    } else if (item) { now.rows.push({ ...row(line, item[1]), ...place }); last = n; }
    else if (isUnder(line) && last === n - 1 && now.rows.length) { now.rows[now.rows.length - 1].more!.push(line.trim()); last = n; }
  }
  for (const s of sections) for (const r of s.rows) r.of = same.get(`${r.from}\n${r.line}`)!;
  const num = (x: string | undefined) => (/^[0-9]{1,6}$/.test(x ?? "") ? +x! : null), remind = num(head.remind);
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
type Which = { line: string; from: string; at: number; of: number };
export type Op = ({ do: "edit"; text: string } & Which) | { do: "add"; heading: string; text: string; columns?: string }
  | ({ do: "move"; heading: string; text: string; columns?: string } & Which) | { do: "front"; key: string; value: string };

const codedIn = (lines: string[], begin: number): boolean[] => {
  let inside = false;
  return lines.map((x, n) => { const mark = n >= begin && FENCE.test(x), now = inside || mark; if (mark) inside = !inside; return now; });
};
/** The line op means; -1: there is another number of such lines than the page saw. */
function nth(lines: string[], begin: number, op: Which): number {
  const code = codedIn(lines, begin), found: number[] = [];
  let now = "";
  for (let n = begin; n < lines.length; n++) {
    if (code[n]) continue;
    if (headingOf(lines[n]) !== null) now = lines[n].trimEnd();
    else if (now === op.from && lines[n].trimEnd() === op.line) found.push(n);
  }
  return found.length === op.of ? found[op.at] ?? -1 : -1;
}
/** The first line after a row that does not belong to it. A block of code goes whole, or its last fence would hide what comes after. */
function below(lines: string[], n: number): number {
  for (n++; n < lines.length && isUnder(lines[n]); n++) if (FENCE.test(lines[n])) {
    const close = lines.findIndex((x, k) => k > n && FENCE.test(x));
    if (close > 0) n = close;
  }
  return n;
}
/** The last line of the table with this head. */
function tableEnd(lines: string[], code: boolean[], columns: string): number {
  const head = (x: string) => JSON.stringify(cells(x).map(squeeze)), want = head(columns.split("\n")[0]);
  let n = lines.findIndex((x, i) => !code[i] && x.trim().startsWith("|") && !lines[i - 1]?.trim().startsWith("|") && i + 1 < lines.length && isRule(lines[i + 1]) && head(x) === want);
  if (n < 0) return -1;
  for (n++; n + 1 < lines.length && lines[n + 1].trim().startsWith("|");) n++;
  return n;
}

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
    const n = nth(lines, begin, op);
    if (n < 0) return null;
    if (op.text && op.do === "edit") { lines[n] = op.text; return lines.join("\n"); }
    const end = op.line.trimStart().startsWith("|") ? n + 1 : below(lines, n);
    added = [op.text, ...lines.slice(n + 1, end)].join("\n");
    lines = [...lines.slice(0, n), ...lines.slice(end)];
    if (op.do === "edit") return lines.join("\n");
  }
  const code = codedIn(lines, begin), heads = lines.map((x, n) => (n >= begin && !code[n] && headingOf(x) !== null ? n : -1)).filter((n) => n >= 0);
  let start: number;
  if (op.heading) {
    const found = heads.find((n) => lines[n].trimEnd() === op.heading);
    if (found === undefined) return `${lines.join("\n").replace(/\n+$/, "")}\n\n${op.heading}\n${op.columns ? op.columns + "\n" : ""}${added}\n`;
    start = found;
  } else { start = lines.findIndex((x, n) => n >= begin && n < (heads[0] ?? lines.length) && x.startsWith("# ")); if (start < 0) start = begin - 1; }
  const end = heads.find((n) => n > start) ?? lines.length;
  const table = op.columns ? tableEnd(lines.slice(start + 1, end), code.slice(start + 1, end), op.columns) : -1;
  if (table >= 0) return [...lines.slice(0, start + table + 2), added, ...lines.slice(start + table + 2)].join("\n");
  let last = -1, keep = start;
  for (let n = start + 1; n < end; n++) {
    if (lines[n].trim()) keep = n;
    const follows = last >= 0 && last === n - 1;
    if (code[n] ? follows && (code[n - 1] || isUnder(lines[n])) : lines[n].trim().startsWith("|") || ITEM.test(lines[n].trimEnd()) || (follows && isUnder(lines[n]))) last = n;
  }
  const fresh = op.columns ? [...(last >= 0 ? [""] : []), op.columns, added] : [added];
  if (last >= 0) return [...lines.slice(0, last + 1), ...fresh, ...lines.slice(last + 1)].join("\n");
  keep++;
  const gap = keep > start + 1 || (!op.heading && start >= begin) ? [""] : [], rest = lines.slice(keep);
  return [...lines.slice(0, keep), ...gap, ...fresh, ...(rest.length && rest[0].trim() ? ["", ...rest] : rest)].join("\n");
}

/** [key before, key now] of the one row a change gave other words: its ticks go with it. A reminder for another time is a new one. */
export function renamed(before: string, now: string): [string, string] | null {
  const rows = (text: string) => { const p = parse(text); return new Map(p.sections.flatMap((s) => s.rows.map((r) => [r.key, [p.type, r.date, r.time].join()] as const))); };
  const a = rows(before), b = rows(now), gone = [...a.keys()].filter((k) => !b.has(k)), made = [...b.keys()].filter((k) => !a.has(k));
  return gone.length === 1 && made.length === 1 && (!a.get(gone[0])!.startsWith("reminders") || a.get(gone[0]) === b.get(made[0])) ? [gone[0], made[0]] : null;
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
    if (action === "tick") { const was = (p.done[b.day] ?? []).filter((k: string) => k !== b.key); p.done[b.day] = b.on ? [...was, b.key] : was;
      const { [b.key]: before, ...at } = p.at?.[b.day] ?? {};
      p.at = { ...p.at, [b.day]: b.on && (b.at || before) ? { ...at, [b.key]: b.at || before } : at };
    }
    else if (action === "edit") {
      const before = p.text, moved = (p.text = apply(p.text, b) ?? p.text) !== before && b.text ? renamed(before, p.text) : null;
      for (const day of moved ? Object.keys(p.done) : []) if (p.done[day].includes(moved![0])) {
        p.done[day] = p.done[day].map((k: string) => (k === moved![0] ? moved![1] : k));
        const { [moved![0]]: when, ...at } = p.at?.[day] ?? {};
        if (when) p.at = { ...p.at, [day]: { ...at, [moved![1]]: when } };
      }
    }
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

/** How many minutes after its time a row of `day` was ticked (at: "10:04", or with its date when that was another day). A row with an end counts from
 *  there. null: it has no time, or it was not late. */
export function lateBy(r: { time?: string; end?: string; date?: string }, day: string, at: string): number | null {
  if (!r.time || !at) return null;
  const minutes = (d: string, t: string) => Date.parse(`${d}T${t}:00Z`) / 60_000, own = r.date || day;
  const due = minutes(r.end && r.end <= r.time ? shift(own, 1) : own, r.end || r.time), late = minutes(at.length > 5 ? at.slice(0, 10) : day, at.slice(-5)) - due;
  return late > 0 ? late : null;
}

// ---- days ----
const at = (day: string) => new Date(day + "T00:00:00Z");
export const weekdayOf = (day: string): number => (at(day).getUTCDay() + 6) % 7;
export function shift(day: string, n: number): string { const d = at(day); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
export const daysUntil = (day: string, today: string): number => Math.round((+at(day) - +at(today)) / 86400_000);
/** The row that counts now ("HH:MM"): the last one that has begun, unless its end is over. -1: none. */
/** yesterday: its rows; one that goes on past midnight (23:30-07:30) is still now, when it is on today too. */
export function currentRow(rows: Row[], now: string, yesterday: Row[] = []): number {
  let found = -1;
  rows.forEach((r, n) => { if (r.time && r.time <= now) found = n; });
  if (found < 0) {
    const night = [...yesterday].reverse().find((r) => r.end && r.end < r.time! && now < r.end);
    return night ? rows.findIndex((r) => r.key === night.key) : -1;
  }
  return found >= 0 && rows[found].end && rows[found].end! > rows[found].time! && rows[found].end! <= now ? -1 : found;
}
