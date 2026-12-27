// What this page keeps in the browser (localStorage), apart for each brain: another brain may be opened at the same address
// (the same port, another folder), and must never get these texts.
let brain = "";
const memory = new Map<string, string>();  // no room in the browser: this tab holds them until it closes

export const ours = (name: string): string => `brainWeb@${brain}.${name}`;
/** The same for a database: "" names none, the brain is not known yet. */
export const brainId = (): string => brain;
export const isOther = (id: unknown): boolean => !!brain && typeof id === "string" && !!id && id !== brain;

/** The brain the server shows (status.brainId). Texts kept before 0.26.2, or before it was known, are its texts. */
export function setBrain(id: string): void {
  if (!id || id === brain) return;
  brain = id;
  try {
    for (const key of keys()) {
      const name = key.match(/^brainWeb(?:@)?\.((?:draft\.|captureQueue$)[\s\S]*)$/)?.[1], value = localStorage.getItem(key);
      if (!name || value === null) continue;
      const there = localStorage.getItem(ours(name));
      localStorage.removeItem(key);  // first: there may be room for only one of them
      try { localStorage.setItem(ours(name), there && name === "captureQueue" ? JSON.stringify([...JSON.parse(value), ...JSON.parse(there)]) : there ?? value); }
      catch { localStorage.setItem(key, value); }
    }
  } catch { /* storage is off */ }
}

export function get(key: string): string | null {
  try { return memory.get(key) ?? localStorage.getItem(key); } catch { return memory.get(key) ?? null; }
}
/** false: no room (or storage is off); this tab holds it. */
export function set(key: string, value: string): boolean {
  try { localStorage.setItem(key, value); memory.delete(key); return true; } catch { memory.set(key, value); return false; }
}
/** true: there was something. */
export function remove(key: string): boolean {
  const held = memory.delete(key);
  try { if (localStorage.getItem(key) === null) return held; localStorage.removeItem(key); return true; } catch { return held; }
}
export function keys(): string[] {
  let all: string[] = [];
  try { all = Array.from({ length: localStorage.length }, (_, i) => localStorage.key(i)!); } catch { /* storage is off */ }
  return [...new Set([...all, ...memory.keys()])];
}
/** Texts that go when this tab closes. */
export const onlyHere = (key = ""): boolean => (key ? memory.has(key) : memory.size > 0);
