// New texts on their way to the server: captures, quick notes, plan items, tasks. Each is written to this browser first
// and leaves it only when the server has answered that it is saved: no signal, a server that restarts or a login that
// ran out loses nothing. Each has an id: one that arrives twice (its answer was lost) is saved once. One the server
// refuses stays here, marked, until the user tries again, takes the text back or deletes it; the ones behind it go on.
import { api, ApiError, later } from "./api";
import { newId } from "./drafts";
import { ours } from "./browser";

export type Item = { id: string; kind: "capture" | "note" | "plan" | "task"; text: string; note: string;
  target: string;  // capture: inbox or private; note: its folder; plan: the day
  at: string; refused?: string };
export type Result = { saved?: string; out?: any; queued?: boolean; refused?: string };
const KEY = () => ours("captureQueue");

let watchers: (() => void)[] = [];
export function onQueue(run: () => void): () => void {
  watchers.push(run);
  return () => { watchers = watchers.filter((w) => w !== run); };
}
if (typeof window !== "undefined") window.addEventListener?.("storage", (e) => { if (e.key === KEY()) changed(); });  // another tab
function changed(): void { watchers.forEach((w) => w()); }

export function pending(): Item[] {
  try {
    const items = JSON.parse(localStorage.getItem(KEY()) || "[]");
    return Array.isArray(items) ? items.filter((x) => x && typeof x.text === "string")
      .map((x) => ({ ...x, id: x.id ?? `old-${x.at}`.replace(/[^0-9A-Za-z-]/g, "-"), kind: x.kind ?? "capture" })) : [];
  } catch { return []; }
}
function save(items: Item[]): void { localStorage.setItem(KEY(), JSON.stringify(items)); changed(); }

/** Keeps its place in the line; false: this browser cannot keep it. */
function put(item: Item): boolean {
  const items = pending(), there = items.some((x) => x.id === item.id);
  try { save(there ? items.map((x) => (x.id === item.id ? item : x)) : [...items, item]); return true; } catch { return false; }
}
export function drop(id: string): void {
  try { save(pending().filter((x) => x.id !== id)); } catch { /* storage is off: nothing was kept */ }
}

async function send(item: Item): Promise<Result> {
  const { id, text, note, target } = item;
  if (item.kind === "capture") return { saved: (await api.act("capture", "add", { id, text, note, target })).saved ?? "" };
  if (item.kind === "plan") return { out: await api.act("plans", "add", { id, text, day: target }) };
  if (item.kind === "task") return { out: await api.act("tasks", "addTask", { id, title: text }) };
  const n = await api.act("notes", "create", { id, folder: target, text });
  if (n.text === text || n.text.startsWith(text)) return { saved: n.path };
  if (text.startsWith(n.text)) return { saved: (await api.act("notes", "save", { path: n.path, text, hash: n.hash })).path };  // made before, with less text
  return { saved: (await api.act("notes", "create", { id: id + "-2", folder: target, text })).path };  // made before and changed since: both stay
}

// One sender at a time, over all tabs where the browser can (navigator.locks).
let running: Promise<unknown> = Promise.resolve();
function alone<T>(job: () => Promise<T>): Promise<T> {
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  const next = running.then(() => (locks ? locks.request(KEY(), job) as Promise<T> : job()));
  running = next.catch(() => {});
  return next;
}

// A new item is on its way for a moment: the waiting list shows it only when that takes long (or did not work).
const fresh = new Set<string>();
export const waiting = (): Item[] => pending().filter((x) => !fresh.has(x.id));

/** Send one new item. saved, out: the server's answer; queued: it waits here; refused: it stays here, marked. Throws when
 *  it was not sent and this browser cannot keep it: the text is only with the caller. */
export async function capture(item: Omit<Item, "id" | "at" | "refused"> & { id?: string }): Promise<Result> {
  const whole: Item = { ...item, id: item.id ?? newId(), at: new Date().toISOString() };
  fresh.add(whole.id);
  const here = put(whole), slow = setTimeout(() => { if (fresh.delete(whole.id)) changed(); }, 4000);
  try {
    return await alone(async () => {
      if (here && !pending().some((x) => x.id === whole.id)) return { saved: "" };  // another tab sent it while it stood in line
      try {
        const out = await send(whole);
        drop(whole.id);
        return out;
      } catch (e) {
        if (!here) throw e;
        if (later(e)) return { queued: true };
        const refused = e instanceof ApiError ? e.code : "other";
        put({ ...whole, refused });
        return { refused };
      }
    });
  } finally {
    clearTimeout(slow);
    if (fresh.delete(whole.id)) changed();
  }
}

/** Send what waits, oldest first; how many arrived. The first one the server cannot take now ends the round. */
export function flush(): Promise<number> {
  return alone(async () => {
    let sent = 0;
    for (const { id } of pending()) {
      const item = pending().find((x) => x.id === id);
      if (!item || item.refused) continue;
      try {
        await send(item);
        drop(id);
        sent++;
      } catch (e) {
        if (later(e)) break;
        put({ ...item, refused: e instanceof ApiError ? e.code : "other" });
      }
    }
    return sent;
  });
}

/** Out of the line, to change or delete it: null when it was sent meanwhile (a send that is running ends first). */
export function take(id: string): Promise<Item | null> {
  return alone(async () => {
    const item = pending().find((x) => x.id === id) ?? null;
    drop(id);
    return item;
  });
}

/** The user asks for one that was refused to be sent again. */
export function again(id: string): Promise<number> {
  const item = pending().find((x) => x.id === id);
  if (item?.refused) put({ ...item, refused: undefined });
  return flush();
}
