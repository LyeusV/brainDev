// What is typed and not yet saved stays in this browser (localStorage) until the server has it: a closed tab, a phone
// without signal or a refused save loses no text. One entry per text and tab:
//   notes:<path> | files:<path>   an edited note or file: its text and the version (hash) it was written on
//   quick:<id>                    a quick note not made yet, with its folder
//   form:<name>                   a form's fields (capture, a new plan item, an open task)
// Two tabs may write on the same note: each keeps its own text and never touches the other's. The text of a closed tab
// is free: the next screen that shows its note takes it over (adopt), or it is sent in the background (resend.ts).
import { get, onlyHere, ours, remove as drop, set, keys } from "./browser";

export type Draft = { text: string; hash?: string; folder?: string; id?: string; at: number };
export type Kept = { name: string; draft: Draft; key: string; tab: string };

const TAB = "brainWeb.tab.";
const HERE = newId();
let watchers: (() => void)[] = [];

export function onDrafts(run: () => void): () => void {
  watchers.push(run);
  return () => { watchers = watchers.filter((w) => w !== run); };
}
const changed = () => watchers.forEach((w) => w());
const own = (name: string) => `${ours("draft.")}${name}\n${HERE}`;

function read(key: string): Draft | null {
  try {
    const d = JSON.parse(get(key) ?? "null");
    return d && typeof d.text === "string" ? d : null;
  } catch { return null; }
}

/** false: this browser cannot keep it (full, or storage is off); only this tab has it, until it closes. */
export function keep(name: string, d: Omit<Draft, "at">): boolean {
  const here = set(own(name), JSON.stringify({ ...d, at: Date.now() }));
  changed();
  return here;
}
/** This tab's text is also there after it closes. */
export const stored = (name: string): boolean => !onlyHere(own(name));

/** This tab's text. */
export function kept(name: string): Draft | null { return read(own(name)); }

function remove(key: string): void {
  if (drop(key)) changed();
}
export function forget(name: string): void { remove(own(name)); }
/** Forget an entry of allKept, if it is still the same text. */
export function forgetEntry(e: Kept): void { if (read(e.key)?.at === e.draft.at) remove(e.key); }

/** Every tab's texts whose name begins with prefix, oldest first. */
export function allKept(prefix: string): Kept[] {
  const out: Kept[] = [], first = ours("draft.");
  for (const key of keys()) {
    if (!key.startsWith(first + prefix)) continue;
    const [name, tab = ""] = key.slice(first.length).split("\n"), draft = read(key);  // no tab: kept by an older version
    if (draft) out.push({ name, draft, key, tab });
  }
  return out.sort((a, b) => a.draft.at - b.draft.at);
}

// Which tabs live: each holds a lock that ends with it (navigator.locks). A browser without it: a text nobody wrote on
// for a while counts as a closed tab's.
const locks = () => (typeof navigator !== "undefined" ? navigator.locks : undefined);
let living = new Set<string>(), lookedAt = 0;
export function tabLives(): void { locks()?.request(TAB + HERE, () => new Promise(() => {})).catch(() => {}); }
export async function lookAround(): Promise<void> {
  const now = Date.now(), held = await locks()?.query().then((q) => q.held ?? [], () => null);
  living = new Set((held ?? []).filter((x) => x.name?.startsWith(TAB)).map((x) => x.name!.slice(TAB.length)));
  lookedAt = held ? now : now - 60_000;
}

const shown = new Set<string>();
/** A text on the screen is saved by its own screen, not in the background. */
export function onScreen(name: string, on: boolean): void { if (on) shown.add(name); else shown.delete(name); }

/** Nobody is writing on it: a closed tab's text, or one this tab shows no more. */
export function free(e: Kept): boolean {
  return e.tab === HERE ? !shown.has(e.name) : e.tab === "" || (!living.has(e.tab) && e.draft.at < lookedAt);
}

/** This tab's text for name, else the newest one a closed tab left: it is this tab's from now on. */
export function adopt(name: string): Draft | null {
  const mine = kept(name);
  if (mine) return mine;
  const left = allKept(name).filter((e) => e.name === name && free(e)).pop();
  if (!left) return null;
  drop(left.key);  // first: there may be room for only one of them
  set(own(name), JSON.stringify(left.draft));
  changed();
  return left.draft;
}

/** The note has another name now by a change of this device (queue.ts): every tab's text for it goes there. hash: the
 *  version these texts were written on, when it had none before. */
export function rename(from: string, to: string, hash: string | null): void {
  const all = from === to ? [] : allKept(from).filter((x) => x.name === from);
  for (const e of all) {
    drop(e.key);  // first: there may be room for only one of them
    set(`${ours("draft.")}${to}${e.tab ? "\n" + e.tab : ""}`, JSON.stringify({ ...e.draft, ...(hash === null ? {} : { hash }) }));
  }
  if (all.length) changed();
}

export function newId(): string {
  return typeof crypto !== "undefined" && crypto.randomUUID ? crypto.randomUUID()
    : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}

/** What to do with a kept text when its note is opened: nothing (same text), go on with it (the note is still the
 *  version it was written on), or ask (the note changed meanwhile). */
export function compare(d: Draft | null, text: string, hash: string): "none" | "goOn" | "ask" {
  return !d || d.text === text ? "none" : d.hash === hash ? "goOn" : "ask";
}

/** A form kept over a version that changed meanwhile (the same fields): what the user changed (was -> mine) on what is
 *  there now. `notes` changed on both sides: both texts stay (both: true), the user puts them in order. */
export function merge<T extends Record<string, any>>(was: T, mine: T, now: T): { form: T; both: boolean } {
  const form: any = { ...now };
  let both = false;
  for (const k of Object.keys(mine)) {
    if (mine[k] === was[k] || mine[k] === now[k]) continue;
    form[k] = mine[k];
    if (k !== "notes" || now[k] === was[k] || !now[k]) continue;
    const added = (text: string) => (was[k] && text.startsWith(was[k]) ? text.slice(was[k].length) : null), a = added(now[k]), b = added(mine[k]);
    form[k] = b !== null ? now[k] + b : a !== null ? mine[k] + a : `${mine[k]}\n\n${now[k]}`;
    both = true;
  }
  return { form, both };
}
