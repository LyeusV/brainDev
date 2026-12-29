// A routine as its note says it (runtime/agent/routinePanel.py), and as a computer has it (runtime/agent/routines.py public).
import type { Op } from "../../lib/overlay";
export type Def = { key: string; name: string; text: string; days: number[]; time: string; agent: string; model: string; effort: string; folder: string; writes: boolean; may: string[]; commands: string[] };
export type Note = Def & { computer: string; bad: boolean; path: string; waits?: boolean };
export type There = Def & { on: boolean; why: string; by: string; last?: { at: number; session: string }; skipped?: { at: number; why: string } };
export const WEB = "web";
const KEYS: (keyof Def)[] = ["key", "name", "text", "days", "time", "agent", "model", "effort", "folder", "writes", "may", "commands"];

export const defOf = (r: Def): Def => Object.fromEntries(KEYS.map((k) => [k, r[k]])) as Def;
/** The computer works by what the note says now. */
export const same = (a: Def, b: Def): boolean => JSON.stringify(defOf(a)) === JSON.stringify(defOf(b));
export const fresh = (): Def => ({ key: "", name: "", text: "", days: [], time: "09:00", agent: "", model: "", effort: "", folder: "", writes: false, may: [], commands: [] });

/** The name of its note: English letters, as everywhere in the brain. */
export function keyOf(name: string, taken: string[]): string {
  const words = name.replace(/ı/g, "i").normalize("NFD").replace(/\p{M}/gu, "").replace(/[^A-Za-z0-9]+/g, " ").trim().split(" ").filter(Boolean);
  const base = (words.map((w, n) => (n ? w[0].toUpperCase() + w.slice(1).toLowerCase() : w.toLowerCase())).join("") || "routine").slice(0, 40);
  const used = new Set(taken.map((x) => x.toLowerCase()));
  for (let n = 1; ; n++) { const key = n === 1 ? base : `${base}${n}`; if (!used.has(key.toLowerCase())) return key; }
}
/** Commands as they are typed, one in a line; null: one that cannot be a rule. */
export function commandsOf(text: string): string[] | null {
  const all = text.split("\n").map((x) => x.trim()).filter(Boolean);
  return all.every((x) => /^[A-Za-z0-9][A-Za-z0-9 ._/:=@-]{0,199}$/.test(x)) && all.length <= 30 ? [...new Set(all)] : null;
}
/** A server is chosen whole, or only some of its tools. */
export function pickTool(may: string[], server: string, tool: string, all: string[]): string[] {
  const rest = may.filter((x) => x !== server && !x.startsWith(server + "/"));
  if (!tool) return may.length === rest.length ? [...may, server] : rest;
  const now = new Set(may.includes(server) ? all : may.filter((x) => x.startsWith(server + "/")).map((x) => x.slice(server.length + 1)));
  if (!now.delete(tool)) now.add(tool);
  return now.size === all.length ? [...rest, server] : [...rest, ...all.filter((x) => now.has(x)).map((x) => `${server}/${x}`)];
}

export function overlay(data: any, ops: Op[]): any {
  let all: Note[] = data.routines;
  for (const x of ops) {
    const b = x.body ?? {};
    if (x.action === "save") all = [...all.filter((r) => r.key !== b.routine.key), { ...b.routine, computer: b.computer, bad: false, path: `routines/${b.routine.key}.md`, waits: !x.fresh }];
    else if (x.action === "delete" && !x.refused) all = all.filter((r) => r.key !== b.key);
  }
  return { ...data, routines: [...all].sort((a, b) => (a.time + a.name < b.time + b.name ? -1 : 1)) };
}
