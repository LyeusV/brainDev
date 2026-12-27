// Encrypted rows in this browser's database (AES-GCM). The key lies beside them and cannot be taken out of the browser:
// whoever looks at the files finds no plain text. A database holds the rows of one brain: another brain's (it may have had
// this address before) go when this one first writes; the line has a database for each brain, what waits there is lost for
// nobody. Used by offline.ts (what the device keeps to read), queue.ts (files
// that wait to be sent) and the service worker (sw.ts); no Svelte and no localStorage here.
type Key = { id: string; key: CryptoKey };
type Row = { keyId: string; iv: Uint8Array<ArrayBuffer>; box: ArrayBuffer };
type Stores = { keys: IDBObjectStore; rows: IDBObjectStore };
const VERSION = 2;  // 1: up to 0.31, one box with everything

export const possible = (): boolean => typeof indexedDB !== "undefined" && typeof crypto !== "undefined" && !!crypto.subtle;
const bytes = (value: string | Uint8Array<ArrayBuffer>): Uint8Array<ArrayBuffer> => (typeof value === "string" ? new TextEncoder().encode(value) : value);

export class Box {
  private named: string | (() => string); private owner: () => string; private wanted: () => boolean;
  /** owner: the brain the rows belong to ("": whichever is there, to read only). wanted: false stops a write that is under
   *  way (switched off in another tab). */
  get name(): string { return typeof this.named === "string" ? this.named : this.named(); }
  constructor(name: string | (() => string), owner: () => string, wanted: () => boolean = () => true) { this.named = name; this.owner = owner; this.wanted = wanted; }

  /** One transaction; step may ask further requests until it calls done. */
  private within<T>(mode: IDBTransactionMode, step: (s: Stores, done: (v: T) => void) => void): Promise<T> {
    return new Promise((resolve, reject) => {
      const opening = indexedDB.open(this.name, VERSION);
      opening.onupgradeneeded = () => {
        const db = opening.result;
        for (const old of [...db.objectStoreNames]) db.deleteObjectStore(old);
        db.createObjectStore("keys"); db.createObjectStore("rows");
      };
      opening.onerror = () => reject(opening.error);
      opening.onsuccess = () => {
        const db = opening.result;
        let value: T;
        db.onversionchange = () => db.close();
        try {
          const tx = db.transaction(["keys", "rows"], mode, mode === "readwrite" ? { durability: "strict" } : undefined);
          tx.oncomplete = () => { db.close(); resolve(value); };
          tx.onabort = tx.onerror = () => { db.close(); reject(tx.error); };
          step({ keys: tx.objectStore("keys"), rows: tx.objectStore("rows") }, (v) => { value = v; });
        } catch (e) { db.close(); reject(e); }
      };
    });
  }

  private async key(): Promise<{ owner: string; key: Key } | null> {
    return this.within("readonly", ({ keys }, done: (v: { owner: string; key: Key } | null) => void) => {
      done(null);
      const names = keys.getAllKeys();
      names.onsuccess = () => {
        const owner = this.owner() || String(names.result[0] ?? "");
        if (!names.result.includes(owner)) return;
        const asked = keys.get(owner);
        asked.onsuccess = () => done(asked.result ? { owner, key: asked.result } : null);
      };
    });
  }

  private async keyMade(): Promise<{ owner: string; key: Key }> {
    const there = await this.key();
    if (there) return there;
    const owner = this.owner();
    const made: Key = { id: crypto.randomUUID(), key: await crypto.subtle.generateKey({ name: "AES-GCM", length: 256 }, false, ["encrypt", "decrypt"]) };
    const key = await this.within("readwrite", ({ keys, rows }, done: (v: Key) => void) => {  // another tab may have made one meanwhile
      const asked = keys.get(owner);
      asked.onsuccess = () => {
        if (asked.result) { done(asked.result); return; }
        keys.clear(); rows.clear();
        keys.put(made, owner); done(made);
      };
    });
    return { owner, key };
  }

  /** false: switched off meanwhile (its key is gone), nothing was written. Throws when there is no room. */
  async put(values: [string, string | Uint8Array<ArrayBuffer>][]): Promise<boolean> {
    if (!values.length) return true;
    const { owner, key } = await this.keyMade();
    const sealed = await Promise.all(values.map(async ([id, value]) => {
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const box = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: bytes(`${owner}\n${id}`) }, key.key, bytes(value));
      return [id, { keyId: key.id, iv, box } as Row] as const;
    }));
    return this.within("readwrite", ({ keys, rows }, done) => {
      const asked = keys.get(owner);
      asked.onsuccess = () => {
        const mine = asked.result?.id === key.id && this.wanted();
        if (mine) for (const [id, row] of sealed) rows.put(row, id);
        done(mine);
      };
    });
  }

  /** The rows that are there and can be read, by id. */
  async get(ids: string[]): Promise<Map<string, Uint8Array<ArrayBuffer>>> {
    const out = new Map<string, Uint8Array<ArrayBuffer>>(), known = ids.length ? await this.key() : null;
    if (!known) return out;
    const found = await this.within("readonly", ({ rows }, done: (v: [string, Row][]) => void) => {
      const all: [string, Row][] = [];
      done(all);
      for (const id of ids) { const asked = rows.get(id); asked.onsuccess = () => { if (asked.result) all.push([id, asked.result]); }; }
    });
    await Promise.all(found.map(async ([id, row]) => {
      if (row.keyId !== known.key.id) return;
      try {
        out.set(id, new Uint8Array(await crypto.subtle.decrypt({ name: "AES-GCM", iv: row.iv, additionalData: bytes(`${known.owner}\n${id}`) }, known.key.key, row.box)));
      } catch { /* a broken row is no row */ }
    }));
    return out;
  }
  async text(id: string): Promise<string | undefined> {
    const row = (await this.get([id])).get(id);
    return row && new TextDecoder().decode(row);
  }

  async ids(): Promise<string[]> {
    if (!(await this.key())) return [];
    return this.within("readonly", ({ rows }, done) => { const asked = rows.getAllKeys(); asked.onsuccess = () => done(asked.result.map(String)); });
  }

  async remove(ids: string[]): Promise<void> {
    if (ids.length) await this.within<void>("readwrite", ({ rows }, done) => { for (const id of ids) rows.delete(id); done(); });
  }

  /** Everything, with the key; false: it could not be deleted. */
  async clear(): Promise<boolean> {
    const cleared = await this.within<boolean>("readwrite", ({ keys, rows }, done) => { keys.clear(); rows.clear(); done(true); }).catch(() => false);
    const dropped = await new Promise<boolean>((done) => {  // the empty database too; another tab that has it open keeps it, empty
      const gone = indexedDB.deleteDatabase(this.name);
      gone.onsuccess = () => done(true);
      gone.onerror = gone.onblocked = () => done(false);
    });
    return cleared || dropped;
  }
}
