// Everything the user writes or changes here on its way to the server: captures, files, quick notes, plan items, tasks, and
// every other change (kind "act": a panel's action with its body). Each is written to this browser first and leaves it only
// when the server has answered that it is done: no signal, a server that restarts or a login that ran out loses nothing. Each
// has an id: one that arrives twice (its answer was lost) is done once. They go in the order they were made. A change made on
// another one that still waits stands on it (its note's path, or `of`): it gets the new path and version when that one has
// arrived, and waits while that one is refused. One the server refuses stays here, marked, until the user tries again, takes
// it back or deletes it; those that do not stand on it go on. The screens show what waits as if it were done (overlay.ts).
// Edited texts of notes and files do not go through here: they are drafts (drafts.ts, resend.ts).
import { api, ApiError, later } from "./api";
import { forget, newId, rename } from "./drafts";
import { brainId, get, ours, set } from "./browser";
import { Box } from "./box";
import { wanted } from "./offline";
import { PIECE, piecesOf, sendPieces, type FileOf } from "./pieces";

export type Kind = "capture" | "note" | "plan" | "task" | "file" | "act";
export type Item = { id: string; kind: Kind; text: string; note: string;
  target: string;  // capture, file: inbox or private; note: its folder; plan: the day; a picture for a note (panel files): private or attachments
  at: string; refused?: string;
  tried?: boolean;  // it was sent once: it may have arrived
  files?: FileOf[];  // capture: sent with it, one card for all; their bytes are in the browser's database, piece by piece
  sent?: string[];  // note: other texts that were sent under this id before (the quick note's popup)
  panel?: string; action?: string; body?: any;  // act; text is what the user reads of it
  form?: { name: string; was: string; mine: string };  // act: the fields of the form it came from, to write on in it
  big?: boolean;  // its content is in the browser's database (file: its bytes; else the whole item, there was no room here)
};
export type New = Omit<Item, "id" | "at" | "refused" | "tried" | "big"> & { id?: string };
export type Result = { saved?: string; out?: any; queued?: boolean; busy?: boolean; refused?: string; dropped?: Item[] };  // dropped: it took back what was never sent
const KEY = () => ours("line"), OLD = () => ours("captureQueue");  // OLD: up to 0.31; a page of that version, still open, may write there
const box = new Box(() => `brainLine@${brainId()}`, () => ours(""));
// Captures with files have a line and a database of their own: a page of 0.49, still open, would send them without the files.
const FILES = () => ours("lineFiles"), fileBox = new Box(() => `brainFiles@${brainId()}`, () => ours(""));
const boxOf = (x: { files?: FileOf[] }): Box => (x.files?.length ? fileBox : box);

let watchers: (() => void)[] = [];
export function onQueue(run: () => void): () => void {
  watchers.push(run);
  return () => { watchers = watchers.filter((w) => w !== run); };
}
if (typeof window !== "undefined") window.addEventListener?.("storage", (e) => { if (e.key === KEY() || e.key === FILES()) changed(); });  // another tab
function changed(): void { watchers.forEach((w) => w()); }

function read(key: string): Item[] {
  try {
    const items = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(items) ? items.filter((x) => x && typeof x.text === "string")
      .map((x) => ({ ...x, id: x.id ?? `old-${x.at}`.replace(/[^0-9A-Za-z-]/g, "-"), kind: x.kind ?? "capture" })) : [];
  } catch { return []; }
}
export function pending(): Item[] {
  const old = read(OLD());
  if (old.length) {  // into the new line, before what is there
    const was = localStorage.getItem(OLD())!, now = read(KEY()), known = new Set(now.map((x) => x.id));
    localStorage.removeItem(OLD());  // first: there may be room for only one of them
    try { localStorage.setItem(KEY(), JSON.stringify([...old.filter((x) => !known.has(x.id)), ...now])); }
    catch { localStorage.setItem(OLD(), was); return [...old, ...now]; }
  }
  return [...read(KEY()), ...read(FILES())];
}
function save(items: Item[]): void {
  for (const [key, its] of [[FILES(), items.filter((x) => x.files?.length)], [KEY(), items.filter((x) => !x.files?.length)]] as const)
    if (its.length || key === KEY()) localStorage.setItem(key, JSON.stringify(its)); else localStorage.removeItem(key);
  changed();
}

/** Keeps its place in the line; false: this browser cannot keep it. */
function put(item: Item): boolean {
  const items = pending(), there = items.some((x) => x.id === item.id);
  try { save(there ? items.map((x) => (x.id === item.id ? item : x)) : [...items, item]); return true; } catch { return false; }
}
/** One at a time over all tabs: a content and its place in the line are written together, and the sweep sees both or none. */
const inBox = <T>(job: () => Promise<T>): Promise<T> =>
  (typeof navigator !== "undefined" && navigator.locks ? navigator.locks.request(`${KEY()}.box`, job) as Promise<T> : job());
/** Into the browser's database when it is a file, or the line has no room for its text. */
const putBig = (item: Item, file?: Blob): Promise<boolean> => inBox(async () => {
  try {
    await boxOf(item).put([[item.id, file ? new Uint8Array(await file.arrayBuffer()) : JSON.stringify(item)]]);
    const { id, kind, note, target, at, panel, action, text, files } = item;
    if (put(file ? { ...item, big: true } : { id, kind, note, target, at, panel, action, files, text: text.slice(0, 200), big: true,
      ...(item.body ? { body: Object.fromEntries(Object.entries(item.body).filter(([, v]) => JSON.stringify(v ?? null).length < 300)) } : {}) })) return true;
    await boxOf(item).remove([id]);
  } catch { /* no room there either, or a private window */ }
  return false;
});
const pieceId = (f: FileOf, n: number) => `${f.id}/${n}`;
const rowsOf = (x: Item): string[] => [...(x.big ? [x.id] : []), ...(x.files ?? []).flatMap((f) => Array.from({ length: piecesOf(f.size) }, (_, n) => pieceId(f, n)))];
/** What it had in the database goes, unless another one names it too (a capture that was changed: the same files, a new id). */
function clearRows(x: Item): void {
  const others = new Set(pending().filter((y) => y.id !== x.id).flatMap((y) => (y.files ?? []).map((f) => f.id)));
  const rows = rowsOf({ ...x, files: x.files?.filter((f) => !others.has(f.id)) });
  if (rows.length) boxOf(x).remove(rows).catch(() => {});
}
/** The files of a capture into the browser's database, then the capture into the line. */
async function putFiles(item: Item, files: File[]): Promise<boolean> {
  let whole = false;
  const kept = await inBox(async () => {
    try {
      for (const [n, f] of item.files!.entries()) for (let i = 0; i < piecesOf(f.size); i++)
        if (!(await fileBox.put([[pieceId(f, i), new Uint8Array(await files[n].slice(i * PIECE, (i + 1) * PIECE).arrayBuffer())]]))) return false;
      whole = true;
      return put(item);
    } catch { return false; }  // no room, or a private window
  });
  if (kept || whole && await putBig(item)) return true;
  clearRows(item);
  return false;
}
async function piece(f: FileOf, n: number): Promise<Blob | null> {
  const bytes = (await fileBox.get([pieceId(f, n)])).get(pieceId(f, n));
  return bytes ? new Blob([bytes]) : null;
}
/** The files of one that waits, to change it in the form; null: this device has lost one. */
async function filesOf(x: Item): Promise<File[] | null> {
  const out: File[] = [];
  for (const f of x.files ?? []) {
    const all = await Promise.all(Array.from({ length: piecesOf(f.size) }, (_, n) => piece(f, n)));
    if (all.some((b) => !b)) return null;
    out.push(new File(all as Blob[], f.name, { type: f.type }));
  }
  return out;
}

/** The item with its content; null: that is gone (the browser cleared it). */
export async function whole(item: Item): Promise<{ item: Item; file?: Uint8Array<ArrayBuffer> } | null> {
  if (!item.big) return { item };
  const bytes = (await boxOf(item).get([item.id])).get(item.id);
  if (!bytes) return null;
  if (item.kind === "file") return { item, file: bytes };
  const kept = JSON.parse(new TextDecoder().decode(bytes)) as Item;
  return { item: { ...kept, tried: item.tried, ...(kept.body ? { body: { ...kept.body, ...item.body } } : {}) } };  // path and version may be newer
}
export function drop(id: string): void {
  try {
    const items = pending(), it = items.find((x) => x.id === id);
    save(items.filter((x) => x.id !== id));
    if (it) clearRows(it);
  } catch { /* storage is off: nothing was kept */ }
}

// ---- notes that have no name yet ----
// A note or task made here has its place in the lists before the server has given it a name: <folder>/~<id>.md.
export const waitingPath = (folder: string, id: string): string => `${folder ? folder + "/" : ""}~${id}.md`;
export const isWaiting = (path: string): boolean => /(^|\/)~[0-9A-Za-z-]{8,64}\.md$/.test(path);
const idOf = (path: string) => path.slice(path.lastIndexOf("~") + 1, -3);
export const folderOf = (x: Item): string => (x.kind === "note" ? x.target : "tasks");
/** The path an item makes a note at, for those that stand on it. */
const makes = (x: Item): string => (x.kind === "note" || x.kind === "task" || (x.kind === "act" && ["addTask", "promote"].includes(x.action!))
  ? waitingPath(folderOf(x), x.id) : "");

export type Made = { path: string; hash: string };
let arrivals: ((item: Item, out: any, made?: Made) => void)[] = [];
/** run: a change of this page has arrived; out: the server's answer (the panel's new data). */
export function onArrived(run: (item: Item, out: any, made?: Made) => void): () => void {
  arrivals.push(run);
  return () => { arrivals = arrivals.filter((w) => w !== run); };
}

// The names notes got that were made here: for a text or a change of another tab that still says the first name.
const NAMES = () => ours("named");
type Named = Record<string, Made & { was: string }>;
const named = (): Named => { try { return JSON.parse(get(NAMES()) ?? "{}"); } catch { return {}; } };
function nameKept(from: string, made: Made): void {
  const all = Object.entries(named()).filter(([id, x]) => id !== idOf(from) && x.path !== from).slice(-99);
  set(NAMES(), JSON.stringify(Object.fromEntries([...all, [idOf(from), { ...made, was: from }]])));
}
/** What the server made of a note that waited here; undefined: it still waits, or was taken back. */
export const landedAt = (path: string): Made | undefined => (isWaiting(path) ? named()[idOf(path)] : undefined);
/** Texts typed on a note while it had no name yet go to the note it became (all tabs; also when the page went away in between). */
export function settleNames(): void {
  for (const x of Object.values(named())) rename("notes:" + x.was, "notes:" + x.path, x.hash);
}

/** It has arrived: out of the line, and those that stand on it get what it made, all in one write. */
function arrived(item: Item, out: any, made?: Made): void {
  const isNew = !!makes(item), from = makes(item) || item.body?.path || "", items = pending().filter((x) => x.id !== item.id);
  if (made && isNew) nameKept(from, made);  // first: the page may go away between the two writes
  if (made && from) for (const x of items) if (x.body?.path === from) x.body = { ...x.body, path: made.path, ...("hash" in x.body ? { hash: made.hash } : {}) };
  try { save(items); } catch { /* storage is off */ }
  clearRows(item);
  if (made && from) rename("notes:" + from, "notes:" + made.path, isNew ? made.hash : null);  // a text on an older note: it stays the one it was written on, the page asks
  arrivals.forEach((run) => run(item, out, made));
}

// ---- sending ----
const ELSE = "changedElsewhere";  // a version no note has: the page asks
/** As the server keeps a text. */
const clean = (text: string): string => text.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").replace(/\p{Surrogate}/gu, "\uFFFD").trimEnd();
type Sent = Result & { made?: Made; busy?: boolean };
const parts = new Map<string, number>(), asked = new Set<string>();  // asked: their card was asked for, the answer may be lost
/** How much of its files is there (0 to 1); undefined: they are not on their way. */
export const partOf = (id: string): number | undefined => parts.get(id);
/** A capture with its files: these first, what the server has of them already is not sent again; then the card. */
async function sendTogether(item: Item, read: (f: FileOf, n: number) => Promise<Blob | null>): Promise<Sent> {
  const { id, text, note, target } = item, files = item.files!, all = files.reduce((n, f) => n + f.size, 0);
  const card = async (): Promise<Sent> => {
    asked.add(id);
    return { saved: (await api.act("capture", "add", { id, text, note, target, files: files.map(({ id, name, size }) => ({ id, name, size })) }, 180_000)).saved ?? "" };
  };
  try {
    if (item.tried || asked.has(id)) try { return await card(); } catch (e) { if (!(e instanceof ApiError) || e.code !== "partsMissing") throw e; }  // it may be there: not 95 MB for nothing
    for (let tries = 0; ; tries++) {
      let before = 0;
      for (const f of files) {
        const tell = (have: number) => { parts.set(id, (before + have) / all); changed(); };
        tell(0);
        if (!(await sendPieces(f, (n) => read(f, n), api.part, tell))) throw new ApiError("lostHere", "", 400);
        before += f.size;
      }
      try { return await card(); }
      catch (e) { if (tries || !(e instanceof ApiError) || e.code !== "partsMissing") throw e; }  // the server has cleared them meanwhile: once more
    }
  } finally { parts.delete(id); changed(); }
}
async function send(item: Item, file?: Uint8Array<ArrayBuffer>, files?: File[]): Promise<Sent> {
  const { id, text, note, target } = item;
  if (item.files?.length) return sendTogether(item, files ? async (f, n) => files[item.files!.indexOf(f)].slice(n * PIECE, (n + 1) * PIECE) : piece);
  if (item.kind === "capture") return { saved: (await api.act("capture", "add", { id, text, note, target })).saved ?? "" };
  if (item.kind === "file" && item.panel === "files") return { out: await api.attach(new File([file!], text), target === "private", id) };
  if (item.kind === "file") return { saved: (await api.upload(new File([file!], text), { id, target, note })).saved };
  if (item.kind === "plan") return { out: await api.act("plans", "add", { id, text, day: target }) };
  if (item.kind === "task") { const out = await api.act("tasks", "addTask", { id, op: id, title: text }); return { out, made: out.made }; }
  if (item.kind === "act") {
    const own = item.panel === "plans" || item.action === "addTask";  // these know their change by its id too
    const out = await api.act(item.panel!, item.action!, { ...item.body, op: id, ...(own ? { id } : {}) }, item.panel === "sync" ? 600_000 : undefined);
    return { out, made: out?.made ?? (out?.path && out.hash ? { path: out.path, hash: out.hash } : undefined) };
  }
  // Sent before, and it is not as it was sent: somebody has written on it. What was typed here on the first text must not go over that.
  const n = await api.act("notes", "create", { id, folder: target, text }), same = clean(n.text) === clean(text);
  const done = (x: any): Sent => ({ saved: x.path, made: { path: x.path, hash: x === n && item.tried && !same ? ELSE : x.hash } });
  if (same || (!item.sent && n.text.startsWith(text))) return done(n);
  if (item.sent ? item.sent.includes(n.text) : text.startsWith(n.text)) return done(await api.act("notes", "save", { path: n.path, text, hash: n.hash }));  // made before, with less text
  if (item.tried && !item.sent) return done(n);  // it did arrive, and somebody has written on it since
  return done(await api.act("notes", "create", { id: id + "-2", folder: target, text }));  // made before and changed since: both stay
}

// Lines of their own for what takes long (a picture or a capture with a link; captures with files, maybe for minutes; "Sync now"): they
// do not hold up the others. One
// sender at a time in each, over all tabs where the browser can (navigator.locks).
type Lane = "slow" | "fast" | "sync" | "files";
const LANES: Lane[] = ["fast", "slow", "sync", "files"];
const laneOf = (x: { kind: Kind; panel?: string; files?: FileOf[] }): Lane => (x.panel === "sync" ? "sync" : x.files?.length ? "files" : x.kind === "file" || x.kind === "capture" ? "slow" : "fast");
const running: Record<Lane, Promise<unknown>> = { slow: Promise.resolve(), fast: Promise.resolve(), sync: Promise.resolve(), files: Promise.resolve() };
function alone<T>(lane: Lane, job: () => Promise<T>): Promise<T> {
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  const next = running[lane].then(() => (locks ? locks.request(lane === "slow" ? OLD() : `${KEY()}.${lane}`, job) as Promise<T> : job()));
  running[lane] = next.catch(() => {});
  return next;
}

// A new item is on its way for a moment: the waiting list shows it only when that takes long (or did not work).
const fresh = new Set<string>();
export const waiting = (): Item[] => pending().filter((x) => !fresh.has(x.id));
// While the page knows that the server does not answer, nothing is tried: what was never sent can still be taken back whole.
let held = false, onHeld = (): void => {};
/** run: something new waits (the page looks whether the server is there again). */
export function hold(on: boolean, run = onHeld): void { held = on; onHeld = run; }
export const isFresh = (id: string): boolean => fresh.has(id);

/** It takes something away, and the server refused: the thing is still there (the screens show it again). */
export const isStillThere = (x: Item): boolean => !!x.refused && x.kind === "act" && ["trash", "trashTask", "deleteItem", "deleteRepeat"].includes(x.action!);

/** What an item stands on: the ids of those before it in the line. held: those are not refused, only late; then the order counts too. */
function under(item: Item, before: Item[], held = false): string[] {
  const path = item.body?.path, of = item.body?.of ?? item.body?.itemId, key = repeatOf(item);
  return before.filter((x) => !isStillThere(x) && (held || !otherRow(item, x)) && (x.id === of || (!!key && repeatOf(x) === key) || (!!path && (makes(x) === path || x.body?.path === path)))).map((x) => x.id);
}
/** The repeating plan item it is about. */
const repeatOf = (x: Item): string => (x.panel === "plans" && x.action!.endsWith("Repeat") ? x.body.key : "");
/** Two changes of a panel, each on a row of its own: the one goes when the other is refused. */
const otherRow = (a: Item, b: Item): boolean => [a, b].every((x) => x.panel === "panel" && x.action === "edit" && !x.big)
  && (a.body.do === "front" ? b.body.key !== a.body.key : ![a.body.line, a.body.text].some((x) => x && [b.body.line, b.body.text].includes(x)));
/** The item and all that stand on it. */
export function chain(id: string): Item[] {
  const items = pending(), out: Item[] = items.filter((x) => x.id === id);
  items.forEach((x, n) => { if (!out.includes(x) && under(x, items.slice(0, n)).some((u) => out.some((o) => o.id === u))) out.push(x); });
  return out;
}

/** Send one, as it is in the line now. */
async function go(item: Item): Promise<Result & { busy?: boolean }> {
  const there = landedAt(item.body?.path ?? "");  // another tab's note has its name now
  if (there) item = { ...item, body: { ...item.body, path: there.path, ...("hash" in item.body ? { hash: there.hash } : {}) } };
  const full = await whole(item);
  if (!full) { change(item.id, { refused: "lostHere" }); return { refused: "lostHere" }; }
  if (isWaiting(item.body?.path ?? "")) { change(item.id, { refused: "notFound" }); return { refused: "notFound" }; }  // the note it is about was taken back
  change(item.id, { tried: true });
  try {
    const { made, ...out } = await send(full.item, full.file);
    arrived({ ...item, text: full.item.text }, out.out, made);  // the line has only the beginning of a long one
    return out;
  } catch (e) {
    if (later(e)) return { queued: true, ...(e instanceof ApiError && e.code === "busy" ? { busy: true } : {}) };
    const refused = e instanceof ApiError ? e.code : "other";
    change(item.id, { tried: item.tried, refused });  // the server answered: this time nothing was done
    return { refused };
  }
}
/** In the line, when it is still there. */
function change(id: string, now: Partial<Item>): void {
  try { save(pending().map((x) => (x.id === id ? { ...x, ...now } : x))); } catch { /* no room for a few letters: it is sent all the same */ }
}

/** A delete of something that was made here and never sent: what makes it. */
function neverSent(item: Item, items: Item[]): Item | undefined {
  if (item.kind !== "act" || !["deleteItem", "trashTask", "trash", "deleteRepeat"].includes(item.action!)) return undefined;
  if (item.action === "deleteRepeat") return items.find((x) => x.action === "addRepeat" && !x.tried && repeatOf(x) === repeatOf(item));
  let of = item.body.of, path = item.body.path;
  for (const x of [...items].reverse()) {
    if (x.id !== of && !(path && makes(x) === path)) continue;
    if (x.action === "promote" || x.tried) return undefined;
    if (["note", "plan", "task"].includes(x.kind) || ["add", "addTask"].includes(x.action!)) return x;
    of = x.body?.of; path = undefined;
  }
  return undefined;
}
/** What was taken out of the line, into it again (Undo). */
export function putBack(items: Item[]): void {
  const now = pending();
  try { save([...now, ...items.filter((x) => !now.some((y) => y.id === x.id))]); } catch { /* no room */ }
}

/** With "use without a connection" off (offline.ts) only new texts wait here, as they always did: a change of what is there
 *  is done now or not at all (one whose file is held there does wait: a part of it may be done), and no file is written on this device. */
const mayWait = (x: Item): boolean => wanted() || (x.kind === "act" ? ["add", "addTask", "addRepeat"].includes(x.action!) : x.kind !== "file" && !x.files?.length);

/** Send one new item. saved, out: the server's answer; queued: it waits here; refused: it stays here, marked. Throws when
 *  it was not sent and this browser cannot keep it: the text is only with the caller. files: of item.files, in their order;
 *  onKept: they are in the line now, the caller may let go of them. */
export async function capture(item: New, file?: Blob, files?: File[], onKept: () => void = () => {}): Promise<Result> {
  const all: Item = { ...item, id: item.id ?? newId(), at: new Date().toISOString() };
  const before = pending().find((x) => x.id === all.id);
  if (before?.files && before.tried) all.tried = true;
  if (before && before.text !== all.text) all.sent = [...new Set([...(before.sent ?? []), before.text, ...(all.sent ?? [])])];
  if (neverSent(all, pending())) {
    const dropped = await alone(laneOf(all), async () => {  // not while it is on its way
      const maker = neverSent(all, pending()), gone = maker && !maker.big ? chain(maker.id) : [];
      for (const x of gone) drop(x.id);
      return gone;
    });
    if (dropped.length) return { dropped };
  }
  if (held && !mayWait(all)) { onHeld(); throw new ApiError("network"); }
  fresh.add(all.id);
  const slow = setTimeout(() => { if (fresh.delete(all.id)) changed(); }, 4000);
  try {
    const here = files?.length ? mayWait(all) && await putFiles(all, files) : (!file && put(all)) || (mayWait(all) && await putBig(all, file));
    if (here) onKept();
    if (here && held) { onHeld(); return { queued: true }; }
    const done = await alone(laneOf(all), async (): Promise<Result> => {
      if (!here) return sendOnly(all, file, files);
      const items = pending(), now = items.find((x) => x.id === all.id);
      if (!now) return { saved: "" };  // another tab sent it while it stood in line
      const before = items.slice(0, items.indexOf(now)).filter((x) => laneOf(x) === laneOf(now));
      if (["act", "plan"].includes(now.kind) && before.length) return (await round(laneOf(now), now.id)) ?? { queued: true };  // in their order
      return go(now);
    });
    if (!done.queued || done.busy || mayWait(all) || under(all, pending().filter((x) => x.id !== all.id)).length) return done;
    drop(all.id);
    throw new ApiError("network");
  } finally {
    clearTimeout(slow);
    if (fresh.delete(all.id)) changed();
  }
}
async function sendOnly(item: Item, file?: Blob, files?: File[]): Promise<Result> {
  const { made, ...out } = await send(item, file && new Uint8Array(await file.arrayBuffer()), files);
  arrivals.forEach((run) => run(item, out.out, made));
  return out;
}

/** What waits in one line, oldest first, up to the item `until`: its result. The first one that gets no answer ends the round; one whose
 *  file is held by another program there (busy) waits, with those that stand on it, and the others go on. */
async function round(lane: Lane, until?: string, count = { sent: 0 }): Promise<Result | undefined> {
  const stuck = new Set<string>(), late = new Set<string>(), days = new Set<string>();  // days: "all open items to the next day" waits for them, what is added now must not go along
  for (const { id } of pending().filter((x) => laneOf(x) === lane)) {
    const items = pending(), at = items.findIndex((x) => x.id === id), item = items[at];
    if (!item) continue;
    const own = item.kind === "plan" ? [item.target] : item.panel === "plans" ? [item.body?.day, item.body?.newDay] : [];
    if (item.refused || under(item, items.slice(0, at)).some((u) => stuck.has(u)) || under(item, items.slice(0, at), true).some((u) => late.has(u)) || own.some((d) => days.has(d))) { stuck.add(id); if (id === until) return { queued: true }; continue; }
    const r = await go(item);
    if (r.queued && !r.busy) return r;
    if (r.busy) late.add(id);
    if (r.busy && item.action === "moveOpen") own.forEach((d) => d && days.add(d));
    if (r.queued || r.refused) stuck.add(id); else count.sent++;
    if (id === until) return r;
  }
  return undefined;
}

/** Send what waits; how many arrived. */
export async function flush(): Promise<number> {
  const count = { sent: 0 };
  await Promise.all(LANES.map((lane) => pending().some((x) => laneOf(x) === lane) && alone(lane, () => round(lane, undefined, count))));
  return count.sent;
}

/** What was typed on a note that was taken back whole. */
export function forgetText(x: Item): void { if (makes(x)) forget("notes:" + makes(x)); }

/** Out of the line, to change or delete it, with all that stand on it: null when it was sent meanwhile (a send that is
 *  running ends first). withFiles: got: its files, for the form; it stays here, marked, until the form has sent it (the page may go
 *  away with them), also when it has lost one. */
export async function take(id: string, withFiles = false): Promise<Item & { got?: File[] } | null> {
  const found = pending().find((x) => x.id === id);
  if (!found) return null;
  return alone(laneOf(found), async () => {
    const now = pending().find((x) => x.id === id), item = now ? (await whole(now))?.item ?? now : null;
    const got = now?.files && withFiles ? await filesOf(now) : undefined;
    if (got === null) { change(id, { refused: "lostHere" }); return null; }
    if (got) { change(id, { refused: "editing" }); return { ...item!, ...(now!.tried ? { tried: true } : {}), got }; }
    if (now) for (const x of chain(id)) drop(x.id);
    return item && now?.tried ? { ...item, tried: true } : item;
  });
}

/** The user asks for one that was refused to be sent again; body: with this changed in it. */
export function again(id: string, body?: any): Promise<number> {
  const item = pending().find((x) => x.id === id);
  if (item?.refused) change(id, { refused: undefined, ...(body && item.body ? { body: { ...item.body, ...body } } : {}) });
  return flush();
}

/** Contents in the database that no item of the line names (the page went away between the two writes). */
export async function sweepLine(): Promise<void> {
  await inBox(async () => {
    const known = new Set([...fresh, ...pending().flatMap((x) => [x.id, ...(x.files ?? []).map((f) => f.id)])]);
    for (const b of [box, fileBox]) await b.remove((await b.ids()).filter((row) => !known.has(row.split("/")[0])));
  }).catch(() => { /* the next time */ });
}
