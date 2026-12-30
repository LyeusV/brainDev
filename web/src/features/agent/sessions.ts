// The list of sessions: the projects, what is on top, what is new. No Svelte here: test/agent.test.mts runs it.
export type Row = { id: string; title: string; agent: string; cwd: string; state: string; at: number; made: number };
export const busy = (s: { state: string }): boolean => s.state === "asks" || s.state === "running";
export type Group<T> = { key: string; name: string; rows: T[] };
/** By project: the folder a session works in. The one used last on top, in it the newest session. The same folder name on two computers is
 *  one project; two folders of one name on the same computer are told apart by the folder above. machine: where a session runs. */
export function byProject<T extends Row>(all: T[], machine: (s: T) => string): Group<T>[] {
  const parts = (s: T) => s.cwd.replace(/\\/g, "/").split("/").filter(Boolean), low = (x: string[]) => x.join("/").toLowerCase();
  const paths = new Map<string, Set<string>>();  // the ends of the folders on one computer, and the folders that have them
  for (const s of all) {
    const p = parts(s);
    for (let n = 1; n <= p.length; n++) {
      const end = machine(s) + "\n" + low(p.slice(-n));
      paths.set(end, (paths.get(end) ?? new Set()).add(low(p)));
    }
  }
  const twice = new Set([...paths].filter(([, whole]) => whole.size > 1).map(([end]) => end.split("\n")[1]));
  const out = new Map<string, Group<T>>();
  for (const s of [...all].sort((a, b) => b.at - a.at)) {
    const p = parts(s);
    let n = 1;
    while (n < p.length && twice.has(low(p.slice(-n)))) n++;
    const key = low(p.slice(-n)), group = out.get(key) ?? { key, name: p.slice(-n).join("/") || s.cwd, rows: [] };
    group.rows.push(s);
    out.set(key, group);
  }
  return [...out.values()];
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
