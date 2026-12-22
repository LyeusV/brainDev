// Captures and quick notes on their way to the server. Each is written to this browser first and leaves it only when
// the server has answered that it is saved: no signal, a server that restarts or a login that ran out loses nothing.
// Each has an id: one that arrives twice (its answer was lost) is saved once. Refused for good (too long ...): it stays
// here, marked, until the user takes the text back or deletes it.
import { api, ApiError } from "./api";
import { newId } from "./drafts";

export type Item = { id: string; kind: "capture" | "note"; text: string; note: string; target: string; at: string; refused?: string };
const KEY = "brainWeb.captureQueue";
const FOR_GOOD = [400, 413];  // any other answer (no network, 401, 403, 429, 5xx) may be different next time

export function pending(): Item[] {
  try {
    const items = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(items) ? items.filter((x) => x && typeof x.text === "string")
      .map((x) => ({ ...x, id: x.id ?? `old-${x.at}`.replace(/[^0-9A-Za-z-]/g, "-"), kind: x.kind ?? "capture" })) : [];
  } catch { return []; }
}
function save(items: Item[]): void { localStorage.setItem(KEY, JSON.stringify(items)); }

function put(item: Item): boolean {
  try { save([...pending().filter((x) => x.id !== item.id), item]); return true; } catch { return false; }
}
export function drop(id: string): void {
  try { save(pending().filter((x) => x.id !== id)); } catch { /* storage is off: nothing was kept */ }
}

async function send(item: Item): Promise<string> {
  if (item.kind === "capture") {
    return (await api.act("capture", "add", { id: item.id, text: item.text, note: item.note, target: item.target })).saved ?? "";
  }
  const n = await api.act("notes", "create", { id: item.id, folder: item.target, text: item.text });
  if (n.text === item.text || n.text.startsWith(item.text)) return n.path;
  if (item.text.startsWith(n.text)) return (await api.act("notes", "save", { path: n.path, text: item.text, hash: n.hash })).path;  // made before, with less text
  return (await api.act("notes", "create", { id: item.id + "-2", folder: item.target, text: item.text })).path;  // made before and changed since: both stay
}

// One sender at a time, over all tabs where the browser can (navigator.locks).
let running: Promise<unknown> = Promise.resolve();
function alone<T>(job: () => Promise<T>): Promise<T> {
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  const next = running.then(() => (locks ? locks.request(KEY, job) as Promise<T> : job()));
  running = next.catch(() => {});
  return next;
}

/** Send one new item. saved: its path; queued: it waits here. Throws when it is refused, or not kept here either. */
export function capture(item: Omit<Item, "id" | "at" | "refused"> & { id?: string }): Promise<{ saved?: string; queued?: boolean }> {
  const whole: Item = { ...item, id: item.id ?? newId(), at: new Date().toISOString() };
  const here = put(whole);
  return alone(async () => {
    try {
      const saved = await send(whole);
      drop(whole.id);
      return { saved };
    } catch (e) {
      const forGood = e instanceof ApiError && FOR_GOOD.includes(e.status);
      if (forGood) drop(whole.id);  // the text is still in the form
      if (forGood || !here) throw e;
      return { queued: true };
    }
  });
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
        if (!(e instanceof ApiError && FOR_GOOD.includes(e.status))) break;
        put({ ...item, refused: e.code });
      }
    }
    return sent;
  });
}
