// The numbered entries of a session (runtime/agent/journal.py) as what the screen shows. No Svelte here: test/agent.test.mts runs it.
export type Entry = { n: number; at: number; t: string; [key: string]: any };
export type Choice = { id: string; name?: string; kind: "allow" | "always" | "deny" };
export type Question = { id: string; question: string; header: string; multi: boolean; options: { label: string; description: string }[] };
export type Item = { key: string; k: "user" | "text" | "think" | "tool" | "ask" | "note" | "quiet" | "changed" | "file" | "end"; at: number; id?: string; text?: string; files?: string[]; by?: string; mode?: string;
  name?: string; title?: string; input?: string; ok?: boolean; out?: string; what?: string; options?: Choice[]; questions?: Question[]; tool?: string;
  order?: string; with?: { name: string; sha: string }[]; now?: boolean; answered?: { by: string; say: string }; how?: string; error?: string; seconds?: number; changed?: Changed[]; all?: number; sha?: string; size?: number; auto?: boolean; there?: boolean; place?: number; behind?: number };
/** A file that is different after a turn (runtime/agent/changes.py); plus null: no text. */
export type Changed = { path: string; was?: string; how: "new" | "gone" | ""; plus: number | null; minus: number | null; diff: string; cut?: boolean };

/** The items with the new entries in them: pieces of one answer together, a tool with its result, a question with its answer. */
export function grown(items: Item[], entries: Entry[]): Item[] {
  const out = [...items];
  const find = (k: string, id: string) => { for (let n = out.length - 1; n >= 0; n--) if (out[n].k === k && out[n].id === id) return n; return -1; };
  const change = (n: number, now: Partial<Item>) => { if (n >= 0) out[n] = { ...out[n], ...now }; };
  const put = (x: Item) => {  // place: found later than it was said, it belongs after the entry with that number; behind: right after that very one
    let to = x.behind === undefined ? -1 : out.findIndex((y) => y.key === String(x.behind));
    if (to >= 0) {
      x.place = out[to].place ?? Number(out[to].key);
      while (out[to + 1]?.behind === x.behind) to++;
      out.splice(to + 1, 0, x);
      return;
    }
    const at = x.place === undefined ? -1 : out.findIndex((y) => (y.place ?? Number(y.key)) > x.place!);
    if (at < 0) out.push(x); else out.splice(at, 0, x);
  };
  for (const e of entries) {
    const { n, at, t, add, from, ...more } = e, key = String(from ?? n);  // from: the server put some pieces together; the key is the same either way
    if (t === "text" || t === "think") {
      const there = find(t, e.id);
      if (there >= 0) change(there, { text: out[there].text + (add ?? "") });
      else put({ key, k: t, at, id: e.id, text: add ?? "", ...(e.place === undefined ? {} : { place: e.place }), ...(e.behind === undefined ? {} : { behind: e.behind }) });
    } else if (t === "toolEnd") change(find("tool", e.id), { ok: !!e.ok, out: e.out ?? "" });
    else if (t === "answered") change(find("ask", e.id), { answered: { by: e.by ?? "", say: e.say ?? "" } });
    else if (t === "back") { const was = out.findIndex((x) => x.k === "user" && x.order === e.order); if (was >= 0) out.splice(was, 1); }  // it waits again
    else if (t === "changed") {  // a long list comes in parts
      const there = find("changed", e.id), files = Array.isArray(e.files) ? e.files : [];
      if (there >= 0) change(there, { changed: [...out[there].changed!, ...files] });
      else out.push({ key, k: "changed", at, id: e.id, changed: files, all: e.all });
    } else if (t === "file") {  // told once, also when its computer was cut off in between
      if (find("file", e.id) < 0) out.push({ ...more, key, k: "file", at } as Item);
    } else if (["user", "tool", "ask", "note", "quiet", "end"].includes(t)) put({ ...more, key, k: t as Item["k"], at } as Item);
  }
  return out;
}

export const FILE_DAYS = 30;  // the server's copy of a file (runtime/agent/hub.py)
/** What the page can do with a file besides saving it. */
export const opens = (name: string): "picture" | "pdf" | "" => (/\.(png|jpe?g|gif|webp)$/i.test(name) ? "picture" : /\.pdf$/i.test(name) ? "pdf" : "");
export const sizeOf = (n: number): string => (n < 1000 ? `${n} B` : n < 1e6 ? `${Math.round(n / 1000)} KB` : `${(n / 1e6).toFixed(1)} MB`);
/** A link in what the agent wrote that is no web address: files of that computer lead nowhere here. The page's own links (a given file) do. */
export const nowhere = (at: Element): boolean => { const a = at.closest?.("a"); return !!a?.closest(".md") && !/^https?:/i.test(a.getAttribute("href") ?? ""); };

/** The answer of each turn that is over: its last text. works: the last turn goes on. */
export function answers(items: Item[], works: boolean): Set<string> {
  const out = new Set<string>();
  let last = "";
  for (const x of items) {
    if (x.k === "text" && x.text?.trim()) last = x.key;
    else if (x.k === "end" || x.k === "user" && !x.now) { if (last) out.add(last); last = ""; }
  }
  if (last && !works) out.add(last);
  return out;
}

/** Steps of the agent that follow each other: one line on the screen, opened by a touch. */
export type Steps = { key: string; k: "steps"; items: Item[] };
export function folded(items: Item[]): (Item | Steps)[] {
  const out: (Item | Steps)[] = [];
  const add = (run: Item[]) => { if (run.filter((x) => x.k === "tool").length > 1) out.push({ key: run[0].key, k: "steps", items: run }); else out.push(...run); };
  let run: Item[] = [];
  for (const x of items) {
    if (x.k === "tool" || x.k === "think") { run.push(x); continue; }
    if (x.k === "quiet") continue;
    add(run); run = [];
    out.push(x);
  }
  add(run);
  const last = items[items.length - 1];
  if (last?.k === "quiet") out.push(last);  // no sign of it: only while that is so
  return out;
}
const KINDS: [string, RegExp][] = [["read", /read|view|open_?file|list_?dir|^ls$/i], ["edit", /edit|write|patch|delete|move|create|replace/i], ["run", /bash|shell|terminal|command|execute/i], ["find", /grep|glob|search|find/i], ["web", /web|fetch|browser|url/i]];
/** What its steps did: [["read", 5], ["run", 2]], in the order they began. */
export function counted(items: Item[]): [string, number][] {
  const n = new Map<string, number>();
  for (const x of items) if (x.k === "tool") { const kind = KINDS.find(([, is]) => is.test(x.name ?? ""))?.[0] ?? "other"; n.set(kind, (n.get(kind) ?? 0) + 1); }
  return [...n];
}
/** The files of all turns, each once: with its differences turn by turn, the newest change first. */
export type Total = { path: string; plus: number; minus: number; how: Changed["how"]; turns: { at: number; x: Changed }[] };
export function changedIn(items: Item[]): Total[] {
  const all = new Map<string, Total>();
  for (const i of items) for (const x of i.k === "changed" ? i.changed! : []) {
    const was = all.get(x.path) ?? (x.was ? all.get(x.was) : undefined);
    all.delete(x.path); if (x.was) all.delete(x.was);
    if (was?.turns[0].x.how === "new" && x.how === "gone") continue;  // made and taken away again
    all.set(x.path, { path: x.path, plus: (was?.plus ?? 0) + (x.plus ?? 0), minus: (was?.minus ?? 0) + (x.minus ?? 0), how: x.how === "gone" ? "gone" : was?.how === "gone" ? "" : was?.how || x.how, turns: [...(was?.turns ?? []), { at: i.at, x }] });
  }
  return [...all.values()].reverse();
}
/** A step's title without the folders of a path. */
export const brief = (title: string): string => (/^(?:[a-z]:[\\/]|[\\/~.]).*$/i.test(title) && !title.includes("\n") && !/\s-|[|;&]/.test(title) ? base(title) : title);

export type Waiting = { id: string; text: string; files: number; with?: { name: string; sha: string }[]; held?: boolean; refused?: string; where: "here" | "server" | "machine"; given?: boolean; from?: number; auto?: boolean };  // from: not before then
/** What waits for this session, oldest first: on this device, on the server, at the computer. Each once: it moves on while we look. */
export function waitingOf(session: string, here: any[], orders: any[], queue: any[], items: Item[] = []): Waiting[] {
  const all: Waiting[] = [
    ...queue.map((q) => ({ id: q.id, text: q.text, files: q.files ?? 0, with: q.with, held: !!q.held, ...(q.from ? { from: q.from, auto: !!q.auto } : {}), where: "machine" as const })),
    ...orders.filter((o) => o.kind === "send" && o.session === session).map((o) => ({ id: o.id, text: o.text, files: 0, with: o.with, refused: o.refused ?? undefined, given: !!o.given, where: "server" as const })),
    ...here.filter((o) => o.kind === "send" && o.session === session).map((o) => ({ id: o.id, text: o.text, files: 0, with: o.with, refused: o.refused, given: !!o.sent, where: (o.sent ? "server" : "here") as Waiting["where"] }))];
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
