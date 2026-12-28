// The numbered entries of a session (runtime/agent/journal.py) as what the screen shows. No Svelte here: test/agent.test.mts runs it.
export type Entry = { n: number; at: number; t: string; [key: string]: any };
export type Choice = { id: string; name?: string; kind: "allow" | "always" | "deny" };
export type Question = { id: string; question: string; header: string; multi: boolean; options: { label: string; description: string }[] };
export type Item = { key: string; k: "user" | "text" | "think" | "tool" | "ask" | "note" | "quiet" | "end"; at: number; id?: string; text?: string; files?: string[]; by?: string; mode?: string;
  name?: string; title?: string; input?: string; ok?: boolean; out?: string; what?: string; options?: Choice[]; questions?: Question[]; tool?: string;
  order?: string; answered?: { by: string; say: string }; how?: string; error?: string; seconds?: number };

/** The items with the new entries in them: pieces of one answer together, a tool with its result, a question with its answer. */
export function grown(items: Item[], entries: Entry[]): Item[] {
  const out = [...items];
  const find = (k: string, id: string) => { for (let n = out.length - 1; n >= 0; n--) if (out[n].k === k && out[n].id === id) return n; return -1; };
  const change = (n: number, now: Partial<Item>) => { if (n >= 0) out[n] = { ...out[n], ...now }; };
  for (const e of entries) {
    const { n, at, t, add, ...more } = e;
    if (t === "text" || t === "think") {
      const there = find(t, e.id);
      if (there >= 0) change(there, { text: out[there].text + (add ?? "") });
      else out.push({ key: String(n), k: t, at, id: e.id, text: add ?? "" });
    } else if (t === "toolEnd") change(find("tool", e.id), { ok: !!e.ok, out: e.out ?? "" });
    else if (t === "answered") change(find("ask", e.id), { answered: { by: e.by ?? "", say: e.say ?? "" } });
    else if (["user", "tool", "ask", "note", "quiet", "end"].includes(t)) out.push({ ...more, key: String(n), k: t as Item["k"], at } as Item);
  }
  return out;
}

export type Waiting = { id: string; text: string; files: number; refused?: string; where: "here" | "server" | "machine"; given?: boolean };
/** What waits for this session, oldest first: on this device, on the server, at the computer. Each once: it moves on while we look. */
export function waitingOf(session: string, here: any[], orders: any[], queue: any[], items: Item[] = []): Waiting[] {
  const all: Waiting[] = [
    ...queue.map((q) => ({ id: q.id, text: q.text, files: q.files ?? 0, where: "machine" as const })),
    ...orders.filter((o) => o.kind === "send" && o.session === session).map((o) => ({ id: o.id, text: o.text, files: 0, refused: o.refused ?? undefined, given: !!o.given, where: "server" as const })),
    ...here.filter((o) => o.kind === "send" && o.session === session).map((o) => ({ id: o.id, text: o.text, files: 0, refused: o.refused, given: !!o.sent, where: (o.sent ? "server" : "here") as Waiting["where"] }))];
  return all.filter((x, n) => all.findIndex((y) => y.id === x.id) === n && !items.some((i) => i.order === x.id));
}

/** A command as it is shown for approval: nothing of it hides. Characters that are not seen or turn the text around by name, long gaps as
 *  what they are. */
export function plainly(text: string): string {
  return text.replace(/\r\n/g, "\n")
    .replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2028-\u202f\u205f-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufffb]|[\u{e0000}-\u{e0fff}\u2800]|\p{Cf}|\p{Default_Ignorable_Code_Point}/gu, (c) => `[U+${c.codePointAt(0)!.toString(16).toUpperCase().padStart(4, "0")}]`)
    .replace(/(\[U\+[0-9A-F]+\])\1{3,}/g, (all, one) => `${one} × ${all.length / one.length} `)
    .replace(/\n(?:[^\S\n]*\n){2,}/g, (gap) => `\n[↵ × ${gap.split("\n").length - 2}]\n`)
    .replace(/[^\S\n]{12,}/g, (gap) => ` [␣ × ${gap.length}] `);
}

/** The last part of a folder's path. */
export const base = (path: string): string => path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;
