// Plan items that come again (runtime/tasks/repeats.py): on which days, as the server counts them. No Svelte here: test/repeats.test.mts.
export type Repeat = { key: string; every: "weekly" | "monthly" | "yearly"; day: string; text: string; remind: number | null; skip: string[]; checked: string; notes: string;
  waits?: boolean; op?: string };
export const EVERY = ["weekly", "monthly", "yearly"] as const;
export const REMIND = [0, 1, 7, 15];  // days before, as offered

const time = (day: string) => Date.parse(day + "T00:00:00Z");
const dayOf = (at: number) => new Date(at).toISOString().slice(0, 10);
export const shift = (day: string, n: number): string => dayOf(time(day) + n * 86_400_000);
/** The days of a month that does not have so many: its last one. */
function inMonth(months: number, day: number): string {
  const y = Math.floor(months / 12), m = months % 12, last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate();
  return dayOf(Date.UTC(y, m, Math.min(day, last)));
}
/** Its days from `since` to `until`, those it is not on left out. */
export function daysOf(r: Pick<Repeat, "every" | "day" | "skip">, since: string, until: string): string[] {
  const out: string[] = [], from = since > r.day ? since : r.day;
  if (r.every === "weekly") {
    for (let at = time(r.day) + 7 * Math.ceil((time(from) - time(r.day)) / 604_800_000) * 86_400_000; at <= time(until); at += 604_800_000) out.push(dayOf(at));
  } else {
    const [y, m, d] = r.day.split("-").map(Number), step = r.every === "monthly" ? 1 : 12, first = y * 12 + m - 1;
    const [fy, fm] = from.split("-").map(Number);
    for (let n = Math.max(0, Math.floor((fy * 12 + fm - 1 - first) / step)); ; n++) {
      const at = inMonth(first + n * step, d);
      if (at > until) break;
      if (at >= from) out.push(at);
    }
  }
  return out.filter((x) => !r.skip.includes(x));
}
/** Those that are not in a plan yet: {day: the ones that come on it}. */
export function coming(repeats: Repeat[], today: string, since: string, until: string): Record<string, Repeat[]> {
  const out: Record<string, Repeat[]> = {}, from = since > today ? since : today;
  for (const r of repeats) for (const d of from > until ? [] : daysOf(r, from, until)) if (d > r.checked) (out[d] ??= []).push(r);
  return out;
}

/** The weeks of a month (2027-01), Monday first, whole. */
export function weeksOf(month: string): string[][] {
  const first = month + "-01", start = shift(first, -((new Date(time(first)).getUTCDay() + 6) % 7)), out: string[][] = [];
  for (let at = start; at.slice(0, 7) <= month; at = shift(at, 7)) out.push(Array.from({ length: 7 }, (_, n) => shift(at, n)));
  return out;
}
export function monthShift(month: string, n: number): string { return inMonth(Number(month.slice(0, 4)) * 12 + Number(month.slice(5)) - 1 + n, 1).slice(0, 7); }

// ---- the notice of a plan item: a line under it ----
const LINE = /^[ \t]*(?:[-*]\s+)?remind:\s*(\d{1,3})(?:\s+days?(?:\s+before)?)?[ \t]*$/m;
export const remindOf = (notes: string): number | null => { const m = LINE.exec(notes); return m ? Math.min(Number(m[1]), 366) : null; };
/** The notes with this notice in them; null: without one. */
export function withRemind(notes: string, days: number | null): string {
  const rest = notes.split("\n").filter((x) => !LINE.test(x)).join("\n");
  return days === null ? rest : `remind: ${days} day${days === 1 ? "" : "s"} before${rest ? "\n" + rest : ""}`;
}
