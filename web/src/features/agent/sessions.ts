// The list of sessions: what is on top, the days, what is new. No Svelte here: test/agent.test.mts runs it.
export type Row = { id: string; title: string; agent: string; cwd: string; state: string; at: number; made: number };
/** What works or waits for the user first, then by day, the newest on top. day: "" for the first group. */
export function grouped<T extends Row>(all: T[], day: (at: number) => string): { day: string; rows: T[] }[] {
  const busy = (s: T) => s.state === "asks" || s.state === "running", out: { day: string; rows: T[] }[] = [];
  const now = all.filter(busy).sort((a, b) => Number(b.state === "asks") - Number(a.state === "asks") || b.at - a.at);
  if (now.length) out.push({ day: "", rows: now });
  for (const s of all.filter((x) => !busy(x)).sort((a, b) => b.at - a.at)) {
    const d = day(s.at);
    if (out.at(-1)?.day !== d) out.push({ day: d, rows: [] });
    out.at(-1)!.rows.push(s);
  }
  return out;
}
/** What it works with: what it said itself, or what was chosen for it. */
export function works(s: { model: string; effort: string; real?: string; realEffort?: string }, agent?: { models?: { id: string; name: string }[] }): string {
  return [s.real || (agent?.models?.find((m) => m.id === s.model)?.name ?? s.model), s.realEffort || s.effort].filter(Boolean).join(" · ");
}
/** What the Agents tab opens on a phone: what was open last ("new": the box of a new session); a session that is gone gives a new one.
 *  told: the server has said which ones there are. */
export const opensWith = (last: string | null, told: boolean, there: (id: string) => boolean): string => (last && last !== "new" && (!told || there(last)) ? last : "new");
/** Every word is somewhere in the name, the agent, the folder or the computer. */
export function found(words: string, ...texts: string[]): boolean {
  const all = texts.join(" ").toLocaleLowerCase();
  return words.toLocaleLowerCase().split(/\s+/).every((w) => all.includes(w));
}
/** Something came since it was last open here. from: when this device began to look; what is older counts as seen. */
export const isNew = (s: Row, seen: Record<string, number>, from: number): boolean => !["running", "asks"].includes(s.state) && s.at > (seen[s.id] ?? from);
