// Reading without a connection (server mode): off until the user switches it on for this device; off, no note is ever
// written here for it. On, the plans of the last and the coming days, the open tasks and the newest notes are fetched now
// and then (runtime/web/panels/offline.py) and kept in this browser's database, encrypted (AES-GCM). The key lies beside
// them and cannot be taken out of the browser: whoever looks at the files finds no plain text, but who opens the page on
// the unlocked device can read. When the server does not answer, the screens get their data from here, to read only.
// Switching it off deletes everything.
import { get, ours, remove, set } from "./browser";

export type Kept = { digest: string; plans: any; tasks: any; notes: { folders: string[]; notes: any[] }; texts: Record<string, any> };
export type Info = { at: number; size: number } | null;

const DB = "brainOffline", EVERY = 5 * 60_000;
const FLAG = () => ours("offlineRead");
const LIMIT = 180_000;  // ms for the whole answer: it is big, a phone's connection may be slow
type Ask = (query: Record<string, string>, limit: number) => Promise<any>;
export const possible = (): boolean => typeof indexedDB !== "undefined" && typeof crypto !== "undefined" && !!crypto.subtle;
export const wanted = (): boolean => get(FLAG()) === "1" && possible();

type Key = { id: string; key: CryptoKey };
type Row = { at: number; size: number; digest: string; keyId: string; iv: Uint8Array<ArrayBuffer>; box: ArrayBuffer };

/** One transaction; step gets the two stores and may ask further requests. */
function within<T>(mode: IDBTransactionMode, step: (keys: IDBObjectStore, data: IDBObjectStore, done: (v: T) => void) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const opening = indexedDB.open(DB, 1);
    opening.onupgradeneeded = () => { opening.result.createObjectStore("keys"); opening.result.createObjectStore("data"); };
    opening.onerror = () => reject(opening.error);
    opening.onsuccess = () => {
      const db = opening.result;
      let value: T;
      db.onversionchange = () => db.close();
      try {
        const tx = db.transaction(["keys", "data"], mode);
        tx.oncomplete = () => { db.close(); resolve(value); };
        tx.onabort = tx.onerror = () => { db.close(); reject(tx.error); };
        step(tx.objectStore("keys"), tx.objectStore("data"), (v) => { value = v; });
      } catch (e) { db.close(); reject(e); }
    };
  });
}
function read<T>(store: "keys" | "data"): Promise<T | undefined> {
  return within("readonly", (keys, data, done) => {
    const asked = (store === "keys" ? keys : data).get(ours(""));
    asked.onsuccess = () => done(asked.result);
  });
}

async function keyOf(): Promise<Key> {
  const there = await read<Key>("keys");
  if (there) return there;
  const made: Key = { id: crypto.randomUUID(), key: await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]) };
  return within("readwrite", (keys, _, done) => {  // another tab may have made one meanwhile
    const asked = keys.get(ours(""));
    asked.onsuccess = () => { if (asked.result) done(asked.result); else { keys.put(made, ours("")); done(made); } };
  });
}

const bound = () => new TextEncoder().encode(ours(""));  // another brain's record is no record of this one

/** false: switched off meanwhile (its key is gone), nothing was written. */
async function write(kept: Kept, k: Key): Promise<boolean> {
  const plain = new TextEncoder().encode(JSON.stringify(kept)), iv = crypto.getRandomValues(new Uint8Array(12));
  const box = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: bound() }, k.key, plain);
  const row: Row = { at: Date.now(), size: box.byteLength, digest: kept.digest, keyId: k.id, iv, box };
  return within("readwrite", (keys, data, done) => {
    const asked = keys.get(ours(""));
    asked.onsuccess = () => {
      const mine = asked.result?.id === k.id && wanted();
      if (mine) { keys.clear(); data.clear(); keys.put(k, ours("")); data.put(row, ours("")); }  // nothing of a brain that was here before
      done(mine);
    };
  });
}

export async function info(): Promise<Info> {
  const row = wanted() ? await read<Row>("data").catch(() => undefined) : undefined;
  return row ? { at: row.at, size: row.size } : null;
}

let last = 0, running: Promise<void> | null = null;
/** Fetch what is new, at most every few minutes (now: at once). ask: the way to the server (api.panel). */
export function refresh(ask: Ask, now = false): Promise<void> {
  if (!wanted() || (!now && Date.now() - last < EVERY)) return Promise.resolve();
  return running ??= (async () => {
    try {
      const k = await keyOf(), row = await read<Row>("data"), mine = row?.keyId === k.id ? row : undefined;
      const got = await ask(mine ? { have: mine.digest } : {}, LIMIT);
      if (!wanted()) return;
      if (got.same && mine) await within("readwrite", (keys, data, done: (v: void) => void) => {
        const asked = keys.get(ours(""));
        asked.onsuccess = () => { if (asked.result?.id === k.id && wanted()) data.put({ ...mine, at: Date.now() }, ours("")); done(); };
      });
      else if (!got.same) await write(got, k);
    } finally { last = Date.now(); running = null; }  // failed too: not again at once
  })();
}

/** Off, and everything kept is deleted, of every brain that was opened at this address. */
export async function switchOff(): Promise<void> {
  remove(FLAG());
  held = null;
  last = 0;
  if (!possible()) return;
  const cleared = await within<boolean>("readwrite", (keys, data, done) => { keys.clear(); data.clear(); done(true); }).catch(() => false);
  const dropped = await new Promise<boolean>((done) => {  // the empty database too; another tab that has it open keeps it, empty
    const gone = indexedDB.deleteDatabase(DB);
    gone.onsuccess = () => done(true);
    gone.onerror = gone.onblocked = () => done(false);
  });
  if (!cleared && !dropped) throw { code: "offlineNotDeleted" };
}

/** Off for this brain: nothing may lie here, also not of a brain that had this address before (its switch is not shown). */
export function sweep(): void { if (typeof indexedDB !== "undefined" && !wanted()) indexedDB.deleteDatabase(DB); }
/** The name of the switch, for a tab that looks whether another one switched it off. */
export const isSwitch = (key: string | null): boolean => key === FLAG();

/** On, with a first copy. Not possible here (no room, a private window): off again, and the error for the user. */
export async function switchOn(ask: Ask): Promise<void> {
  if (!possible() || !set(FLAG(), "1")) { remove(FLAG()); throw { code: "offlineNoRoom" }; }
  try { await running?.catch(() => {}); await refresh(ask, true); }
  catch (e: any) {
    await switchOff().catch(() => {});
    throw typeof e?.code === "string" ? e : { code: "offlineNoRoom" };
  }
}

// ---- reading what is kept ----

let held: { kept: Kept; at: number } | null = null;
/** Into memory, when the server does not answer; false: nothing is kept here. */
export async function load(): Promise<boolean> {
  held = null;
  if (!wanted()) return false;
  try {
    const row = await read<Row>("data"), k = await read<Key>("keys");
    if (!row || !k || row.keyId !== k.id) return false;
    const plain = await crypto.subtle.decrypt({ name: "AES-GCM", iv: row.iv, additionalData: bound() }, k.key, row.box);
    held = { kept: JSON.parse(new TextDecoder().decode(plain)), at: row.at / 1000 };
    return true;
  } catch { return false; }
}
export function letGo(): void { held = null; }
export const keptAt = (): number => held?.at ?? 0;

/** The answer of a panel out of what is kept, marked `kept`; undefined: that is not kept. */
export function answer(panel: string, query: Record<string, string> = {}, day = today()): any {
  return held ? from(held.kept, panel, query, day, held.at) : undefined;
}

function today(): string {
  const d = new Date(), two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}

export function from(k: Kept, panel: string, query: Record<string, string>, day: string, at: number): any {
  if (panel === "plans") return { ...plansOn(k.plans, day), kept: at };
  if (panel === "tasks") return { ...k.tasks, today: day, tasks: k.tasks.tasks.map((x: any) => ({ ...x, late: lateOn(x, day) })), kept: at };
  if (panel === "notes") {
    if (!query.path) return { ...k.notes, kept: at };
    return Object.hasOwn(k.texts, query.path) ? { ...k.texts[query.path], kept: at } : undefined;
  }
  if (panel === "search") return query.path ? undefined : { ...search(k, query.q ?? ""), kept: at };
  return undefined;
}

/** The plans as the server would tell them on this day: they may have been kept yesterday. */
function plansOn(plans: any, day: string): any {
  const all = new Map<string, any>(plans.days.map((d: any) => [d.day, d]));
  if (!all.has(day)) all.set(day, { day, path: `plans/plan-${day}.md`, items: [], open: 0 });
  const days = [...all.values()].map((d) => ({ ...d, today: d.day === day, later: d.day > day }));
  const up = (a: any, b: any) => (a.day < b.day ? -1 : 1);
  return { ...plans, today: day, days: [...days.filter((d) => d.today), ...days.filter((d) => d.later).sort(up),
    ...days.filter((d) => !d.today && !d.later).sort(up).reverse()] };
}
const lateOn = (x: any, day: string): string => (!/^\d{4}-\d\d-\d\d$/.test(x.due ?? "") ? "" : x.due < day ? "late" : x.due === day ? "today" : "");

const folded = (s: string) => s.toLocaleLowerCase("tr").replace(/[ıi̇]/g, "i").normalize("NFKD").replace(/\p{M}/gu, "");
function search(k: Kept, q: string): any {
  const words = folded(q).split(/\s+/).filter(Boolean);
  if (q.trim().length < 2) return { q: q.trim(), results: [], more: false };
  const found = Object.values(k.texts).filter((n) => { const hay = folded(n.path + "\n" + n.text); return words.every((w) => hay.includes(w)); })
    .sort((a, b) => b.modified - a.modified);
  return { q: q.trim(), more: found.length > 30, results: found.slice(0, 30).map((n) => {
    const at = folded(n.text).indexOf(words[0]), start = Math.max(0, at - 70);
    return { path: n.path, hits: 1, snippet: (start ? "..." : "") + n.text.slice(start, start + 220).split(/\s+/).join(" ") };
  }) };
}
