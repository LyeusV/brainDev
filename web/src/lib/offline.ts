// The whole brain without a connection (server mode): off until the user switches it on for this device; off, no note is
// ever written here for it. On, the device keeps every file the page can show and the last answer of every other screen,
// encrypted (box.ts). What changed is fetched now and then: first the list of files with a hash of each, then only the
// contents that are new, part by part; one that was cut off goes on where it stopped. When the server does not answer, the
// screens get their data from here; what is changed meanwhile waits in line (queue.ts). Who opens the page on the unlocked
// device can read it all. Switching it off deletes everything.
import { get, ours, remove, set } from "./browser";
import { Box, possible } from "./box";
import * as kept from "./kept";
import type { Copy, FileRow, Text } from "./kept";

export { possible };
export type Info = { at: number; size: number; files: number; missing: number } | null;
/** The way to the server: a GET of a panel, a POST, a file's bytes. */
export type Ask = { panel: (name: string, query: Record<string, string>, limit: number) => Promise<any>;
  texts: (paths: string[], limit: number) => Promise<any>; raw: (path: string) => Promise<Uint8Array<ArrayBuffer>> };

export const DB = "brainOffline";
const EVERY = 5 * 60_000, SCREENS_EVERY = 60 * 60_000, LIMIT = 180_000;  // ms; LIMIT: a phone's connection may be slow
const FLAG = () => ours("offlineRead");
export const wanted = (): boolean => get(FLAG()) === "1" && possible();
const box = new Box(DB, () => ours(""), wanted);

const LIST = "list", SCREEN = "screen:";
/** Screens that are worked out by the server: their last answer is kept, with its time. Notes, Files and Search come from the files. */
const SCREENS: [string, Record<string, string>][] = [["plans", {}], ["tasks", {}], ["overview", {}], ["capture", {}], ["review", {}], ["sessions", {}],
  ["sync", {}], ["memory", {}], ["trash", {}], ["settings", {}], ["graph", {}], ["usage", {}], ["overview", { health: "1" }], ["files", { broken: "1" }]];
const screenId = (panel: string, query: Record<string, string>) => SCREEN + panel + Object.keys(query).filter((k) => query[k]).sort().map((k) => `?${k}`).join("");

type List = Copy & { at: number; screensAt: number; day: string };
const readList = async (): Promise<List | null> => { const t = await box.text(LIST); try { return t ? JSON.parse(t) : null; } catch { return null; } };

export async function info(): Promise<Info> {
  if (!wanted()) return null;
  try {
    const list = await readList();
    if (!list) return null;
    const here = new Set(await box.ids()), all = list.files.filter((f) => f[3]);
    const missing = all.filter((f) => !here.has(kept.rowOf(f)));
    return { at: list.at, size: all.reduce((n, f) => n + f[1], 0) - missing.reduce((n, f) => n + f[1], 0), files: all.length - missing.length, missing: missing.length };
  } catch { return null; }
}

/** One tab at a time where the browser can; busy: another one is at it. */
async function alone(job: () => Promise<void>): Promise<void> {
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  if (!locks) return job();
  await locks.request(DB, { ifAvailable: true }, async (lock) => { if (lock) await job(); });
}

let last = 0, running: Promise<void> | null = null;
/** Fetch what is new, at most every few minutes (now: at once). */
export function refresh(ask: Ask, now = false): Promise<void> {
  if (!wanted() || (!now && Date.now() - last < EVERY)) return Promise.resolve();
  return running ??= (async () => { try { await alone(() => fetchNew(ask)); } finally { last = Date.now(); running = null; } })();  // failed too: not again at once
}

const sha = async (data: Uint8Array<ArrayBuffer>) => [...new Uint8Array(await crypto.subtle.digest("SHA-256", data))].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 32);

async function fetchNew(ask: Ask): Promise<void> {
  const old = await readList(), got = await ask.panel("offline", { v: "2", ...(old ? { have: old.digest } : {}) }, LIMIT);
  if (!wanted()) return;
  const same = !!(got.same && old), day = today();
  let list: List = same ? { ...old, at: Date.now() } : { digest: got.digest, files: got.files, folders: got.folders, at: Date.now(), screensAt: 0, day };
  const here = new Set(await box.ids()), need = new Map<string, FileRow>();
  for (const f of list.files) if (f[3] && !here.has(kept.rowOf(f))) need.set(kept.rowOf(f), f);

  // Texts first: with the list they are what the screens need. The new list counts when they are all here.
  let paths = [...need.values()].filter((f) => kept.isText(f[0])).map((f) => f[0]);
  while (paths.length) {
    const part = await ask.texts(paths.slice(0, 2000), LIMIT), rest = paths.slice(2000);
    const rows = part.texts as Record<string, Text>;
    if (!(await box.put(Object.values(rows).map((t) => [kept.TEXT_ROW + t.content, JSON.stringify(t)])))) return;
    for (const f of list.files) if (Object.hasOwn(rows, f[0]) && rows[f[0]].content !== f[3]) { f[3] = rows[f[0]].content; list.digest = ""; }  // it changed just now
    paths = [...part.left, ...rest];
  }
  if (!(await box.put([[LIST, JSON.stringify(list)]]))) return;

  // The other screens: when something changed, on a new day, and once an hour (sync, usage, sessions change without a file).
  if (!same || list.day !== day || Date.now() - list.screensAt > SCREENS_EVERY) {
    for (const [panel, query] of SCREENS) {
      let data: any;
      try { data = await ask.panel(panel, query, LIMIT); } catch (e: any) { if (e?.code === "network") throw e; continue; }  // a panel that is switched off, or fails
      if (!(await box.put([[screenId(panel, query), JSON.stringify({ at: Date.now(), data })]]))) return;
    }
    list = { ...list, screensAt: Date.now(), day };
    if (!(await box.put([[LIST, JSON.stringify(list)]]))) return;
  }

  // Pictures and PDFs, the newest first. No room for all: what fits stays (info says how many are missing).
  for (const f of [...need.values()].filter((x) => !kept.isText(x[0])).sort((a, b) => b[2] - a[2])) {
    let data: Uint8Array<ArrayBuffer>;
    try { data = await ask.raw(f[0]); } catch (e: any) { if (e?.code === "network") throw e; continue; }
    if (await sha(data) !== f[3]) continue;  // it changed just now: the next look has it
    try { if (!(await box.put([[kept.rowOf(f), data]]))) return; } catch { break; }
  }
  const used = new Set(list.files.map(kept.rowOf));
  await box.remove((await box.ids()).filter((id) => id !== LIST && !id.startsWith(SCREEN) && !used.has(id)));
}

/** Off, and everything kept is deleted, of every brain that was opened at this address. */
export async function switchOff(): Promise<void> {
  remove(FLAG());
  letGo();
  last = 0;
  if (possible() && !(await box.clear())) throw { code: "offlineNotDeleted" };
}

/** Off for this brain: nothing may lie here, also not of a brain that had this address before (its switch is not shown). */
export function sweep(): void { if (typeof indexedDB !== "undefined" && !wanted()) indexedDB.deleteDatabase(DB); }
/** The name of the switch, for a tab that looks whether another one switched it off. */
export const isSwitch = (key: string | null): boolean => key === FLAG();

/** On, with a first copy. Not possible here (no room, a private window): off again, and the error for the user. */
export async function switchOn(ask: Ask): Promise<void> {
  if (!possible() || !set(FLAG(), "1")) { remove(FLAG()); throw { code: "offlineNoRoom" }; }
  try {
    await (typeof navigator !== "undefined" ? navigator.storage?.persist?.() : null)?.catch?.(() => false);  // the browser does not clear it when room gets short
    await running?.catch(() => {});
    await refresh(ask, true);
    if (!(await readList())) throw { code: "offlineNoRoom" };
  } catch (e: any) {
    if (await readList().catch(() => null)) return;  // the connection went after the texts were here: the rest comes later
    await switchOff().catch(() => {});
    throw typeof e?.code === "string" ? e : { code: "offlineNoRoom" };
  }
}

// ---- reading what is kept ----

let held: List | null = null;
let texts: { path: string; modified: number; text: string }[] | null = null;  // for Search, read once
/** Ready to answer, when the server does not; false: nothing is kept here. */
export async function load(): Promise<boolean> {
  letGo();
  if (!wanted()) return false;
  held = await readList().catch(() => null);
  return !!held;
}
export function letGo(): void { held = null; texts = null; }
export const keptAt = (): number => (held?.at ?? 0) / 1000;

function today(): string {
  const d = new Date(), two = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
}
async function textOf(f: FileRow | undefined): Promise<Text | undefined> {
  const t = f && kept.isText(f[0]) && f[3] ? await box.text(kept.rowOf(f)) : undefined;
  return t ? JSON.parse(t) : undefined;
}

/** The answer of a panel out of what is kept, marked `kept` (when it was fetched); undefined: that is not kept. */
export async function answer(panel: string, query: Record<string, string> = {}, day = today()): Promise<any> {
  const list = held;
  if (!list) return undefined;
  const at = list.at / 1000;
  if (panel === "notes") {
    if (!query.path) return { ...kept.tree(list), kept: at };
    const f = kept.fileAt(list, query.path), t = await textOf(f);
    return f && t ? { ...kept.note(f, t), kept: at } : undefined;
  }
  if (panel === "files" && !query.broken) {
    const f = query.name ? kept.embedded(list, query.name, query.from ?? "") : kept.fileAt(list, query.path ?? "");
    if (f) return { ...kept.file(f, await textOf(f)), kept: at };
    const found = query.name ? undefined : kept.folder(list, query.path ?? "");
    return found && { ...found, kept: at };
  }
  if (panel === "search") {
    if (query.path) return undefined;
    if (!texts) {
      const notes = list.files.filter((f) => f[3] && kept.suffix(f[0]) === ".md"), rows = await box.get([...new Set(notes.map(kept.rowOf))]);
      const read = new Map([...rows].map(([id, row]) => [id, JSON.parse(new TextDecoder().decode(row)).text as string]));
      texts = notes.filter((f) => read.has(kept.rowOf(f))).map((f) => ({ path: f[0], modified: f[2], text: read.get(kept.rowOf(f))! }));
    }
    return { ...kept.search(texts, query.q ?? ""), kept: at };
  }
  const row = await box.text(screenId(panel, query));
  if (!row) return undefined;
  const { at: then, data } = JSON.parse(row);
  return { ...(panel === "plans" ? kept.plansOn(data, day) : panel === "tasks" ? kept.tasksOn(data, day) : data), kept: then / 1000 };
}
