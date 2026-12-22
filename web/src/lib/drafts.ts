// What is typed and not yet saved stays in this browser (localStorage) until the server has it: a closed tab, a phone
// without signal or a refused save loses no text. One entry per text:
//   notes:<path> | files:<path>   an edited note or file: its text and the version (hash) it was written on
//   quick:<id>                    a quick note not made yet, with its folder
//   form:<name>                   a form's fields (capture, a new plan item, an open task)
export type Draft = { text: string; hash?: string; folder?: string; id?: string; at: number };

const KEY = "brainWeb.draft.";
let watchers: (() => void)[] = [];

export function onDrafts(run: () => void): () => void {
  watchers.push(run);
  return () => { watchers = watchers.filter((w) => w !== run); };
}

/** false: this browser cannot keep it (full, or storage is off). */
export function keep(name: string, d: Omit<Draft, "at">): boolean {
  try { localStorage.setItem(KEY + name, JSON.stringify({ ...d, at: Date.now() })); } catch { return false; }
  watchers.forEach((w) => w());
  return true;
}

export function kept(name: string): Draft | null {
  try {
    const d = JSON.parse(localStorage.getItem(KEY + name) ?? "null");
    return d && typeof d.text === "string" ? d : null;
  } catch { return null; }
}

export function forget(name: string): void {
  try { if (localStorage.getItem(KEY + name) === null) return; localStorage.removeItem(KEY + name); } catch { return; }
  watchers.forEach((w) => w());
}

export function allKept(prefix: string): { name: string; draft: Draft }[] {
  const out: { name: string; draft: Draft }[] = [];
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i)!;
      if (!key.startsWith(KEY + prefix)) continue;
      const name = key.slice(KEY.length), draft = kept(name);
      if (draft) out.push({ name, draft });
    }
  } catch { /* storage is off */ }
  return out.sort((a, b) => a.draft.at - b.draft.at);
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
