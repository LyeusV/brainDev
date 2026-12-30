// As much of a browser as src/lib uses, for the tests and for tests/fuzz/webFuzz.py: localStorage and its database (a
// transaction ends when nothing is asked any more; a failed one leaves nothing).
import { registerHooks } from "node:module";

registerHooks({ resolve: (name, context, next) => next(/^\.\.?\//.test(name) && !/\.m?[jt]s$/.test(name) ? name + ".ts" : name, context) });

export const local = new Map<string, string>();
export const disks = new Map<string, { version: number; stores: Map<string, Map<string, any>> }>();
/** full: localStorage has no room; noRoom: the database has none; beforeWrite: runs when a row is about to be written. */
export const state = { full: false, noRoom: false, beforeWrite: null as (() => void) | null };

(globalThis as any).localStorage = {
  getItem: (k: string) => local.get(k) ?? null,
  setItem: (k: string, v: string) => { if (state.full) throw new Error("QuotaExceededError"); local.set(k, String(v)); },
  removeItem: (k: string) => { local.delete(k); },
  key: (i: number) => [...local.keys()][i] ?? null,
  get length() { return local.size; },
};

const later = (run: () => void) => setImmediate(run);
(globalThis as any).indexedDB = {
  open(name: string, version = 1) {
    const r: any = {};
    later(() => {
      const old = disks.get(name), disk = old ?? { version: 0, stores: new Map() };
      disks.set(name, disk);
      r.result = { get objectStoreNames() { return [...disk.stores.keys()]; }, createObjectStore: (n: string) => disk.stores.set(n, new Map()),
        deleteObjectStore: (n: string) => disk.stores.delete(n), close() {}, transaction(_: string[], mode: string) {
          const tx: any = {}, undo = new Map([...disk.stores].map(([n, m]) => [n, new Map(m)]));
          let open = 0;
          const step = (run: () => any) => { const q: any = {}; open++; later(() => { q.result = run(); q.onsuccess?.(); open--; end(); }); return q; };
          const end = () => { if (!open) later(() => { if (!open && !tx.over) { tx.over = true;
            if (tx.failed) { disk.stores = undo; tx.error = new Error("QuotaExceededError"); tx.onabort?.(); } else tx.oncomplete?.(); } }); };
          const write = (run: () => any) => { if (mode !== "readwrite") throw new Error("read only"); return step(run); };
          tx.objectStore = (n: string) => { const store = () => disk.stores.get(n)!; return {
            get: (k: string) => step(() => store().get(k)), getAllKeys: () => step(() => [...store().keys()]),
            put: (v: any, k: string) => { if (n === "rows") { state.beforeWrite?.(); if (state.noRoom) tx.failed = true; } return write(() => store().set(k, v)); },
            add: (v: any, k: string) => write(() => { if (!store().has(k)) store().set(k, v); }),
            delete: (k: string) => write(() => store().delete(k)), clear: () => write(() => store().clear()) }; };
          end();
          return tx;
        } };
      if (disk.version < version) { disk.version = version; r.onupgradeneeded?.(); }
      r.onsuccess?.();
    });
    return r;
  },
  deleteDatabase(name: string) { const r: any = {}; later(() => { disks.delete(name); r.onsuccess?.(); }); return r; },
};
