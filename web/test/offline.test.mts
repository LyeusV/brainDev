// What a device keeps to read without a connection: off by default, encrypted, gone when switched off, and shown like the
// server's own answers.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

registerHooks({ resolve: (name, context, next) => next(/^\.\.?\//.test(name) && !/\.m?[jt]s$/.test(name) ? name + ".ts" : name, context) });

const local = new Map<string, string>();
(globalThis as any).localStorage = {
  getItem: (k: string) => local.get(k) ?? null, setItem: (k: string, v: string) => { local.set(k, String(v)); },
  removeItem: (k: string) => { local.delete(k); }, key: (i: number) => [...local.keys()][i] ?? null, get length() { return local.size; },
};

// As much of the browser's database as lib/offline.ts uses: two stores, a transaction that ends when nothing is asked any more.
let disk: Map<string, Map<string, any>> | null = null, noRoom = false, beforeWrite: (() => void) | null = null;
const later = (run: () => void) => setTimeout(run, 0);
(globalThis as any).indexedDB = {
  open() {
    const r: any = {};
    later(() => {
      const fresh = !disk;
      disk ??= new Map();
      r.result = { createObjectStore: (n: string) => disk!.set(n, new Map()), close() {}, transaction(_: string[], mode: string) {
        const tx: any = {}, undo = new Map([...disk!].map(([n, m]) => [n, new Map(m)]));
        let open = 0;
        const step = (run: () => any) => { const q: any = {}; open++; later(() => { q.result = run(); q.onsuccess?.(); open--; end(); }); return q; };
        const end = () => { if (!open) later(() => { if (!open && !tx.over) { tx.over = true;
          if (tx.failed) { disk = undo; tx.error = new Error("QuotaExceededError"); tx.onabort?.(); } else tx.oncomplete?.(); } }); };
        tx.objectStore = (n: string) => ({ get: (k: string) => step(() => disk!.get(n)!.get(k)),
          put: (v: any, k: string) => { assert.equal(mode, "readwrite"); if (n === "data" && noRoom) tx.failed = true; return step(() => disk!.get(n)!.set(k, v)); },
          clear: () => step(() => disk!.get(n)!.clear()) });
        end();
        return tx;
      } };
      if (fresh) r.onupgradeneeded?.();
      r.onsuccess?.();
    });
    return r;
  },
  deleteDatabase() { const r: any = {}; later(() => { disk = null; r.onsuccess?.(); }); return r; },
};

const { setBrain } = await import("../src/lib/browser.ts");
const offline = await import("../src/lib/offline.ts");

const note = (path: string, text: string, modified = 1) => ({ path, folder: path.split("/")[0], name: path, title: path, text, hash: "h", modified, private: path.startsWith("private/") });
const day = (d: string, today: string) => ({ day: d, path: `plans/plan-${d}.md`, items: [{ line: 3, text: "item of " + d, done: false, notes: "" }], today: d === today, later: d > today, open: 1 });
const sample = () => ({ digest: "d1", plans: { today: "2026-12-26", days: [day("2026-12-26", "2026-12-26"), day("2026-12-27", "2026-12-26"), day("2026-12-25", "2026-12-26")], older: [], openCount: 3, projects: [] },
  tasks: { today: "2026-12-26", statuses: ["inbox", "active"], openCount: 2, projects: [], tasks: [{ path: "tasks/a.md", title: "a", status: "active", due: "2026-12-26", late: "today" }, { path: "tasks/b.md", title: "b", status: "inbox", due: "", late: "" }] },
  notes: { folders: ["notes", "private"], notes: [note("notes/a.md", "x"), note("private/b.md", "y")] },
  texts: { "notes/a.md": note("notes/a.md", "Işık giraffe text"), "private/b.md": note("private/b.md", "secret zebra", 2) } });

let asked: any[];
const server = async (query: any) => { asked.push(query); beforeWrite?.(); const s = sample(); return query.have === s.digest ? { digest: s.digest, same: true } : s; };
beforeEach(async () => { local.clear(); disk = null; noRoom = false; beforeWrite = null; asked = []; offline.letGo(); setBrain("brainA"); await offline.switchOff(); });

test("off by default: nothing is asked for, nothing is written", async () => {
  await offline.refresh(server, true);
  assert.equal(offline.wanted(), false);
  assert.equal(asked.length, 0);
  assert.equal(await offline.load(), false);
  assert.equal(await offline.info(), null);
});

test("on: kept without a readable text, read back without the server", async () => {
  await offline.switchOn(server);
  const row = disk!.get("data")!.values().next().value, key = disk!.get("keys")!.values().next().value;
  assert.equal(key.key.extractable, false);
  await assert.rejects(crypto.subtle.exportKey("raw", key.key));
  const bytes = Buffer.from(row.box).toString("latin1") + JSON.stringify({ ...row, box: 0 }) + JSON.stringify([...local]);
  for (const word of ["giraffe", "zebra", "notes/a.md", "item of"]) assert.ok(!bytes.includes(word), word);
  assert.ok((await offline.info())!.size > 100);
  assert.equal(await offline.load(), true);
  assert.equal(offline.answer("notes", { path: "private/b.md" }).text, "secret zebra");
  assert.ok(offline.answer("notes", { path: "private/b.md" }).kept > 0);
  assert.equal(offline.answer("notes", { path: "notes/other.md" }), undefined);
  assert.equal(offline.answer("notes", { path: "constructor" }), undefined);
  assert.equal(offline.answer("overview"), undefined);
});

test("nothing new: only the time is written; a changed brain is written whole, with another iv", async () => {
  await offline.switchOn(server);
  const first = disk!.get("data")!.values().next().value;
  await new Promise((r) => setTimeout(r, 5));
  await offline.refresh(server, true);
  const second = disk!.get("data")!.values().next().value;
  assert.deepEqual(asked, [{}, { have: "d1" }]);
  assert.ok(second.at > first.at);
  assert.equal(second.box, first.box);
  await offline.refresh(server);  // not again so soon
  assert.equal(asked.length, 2);
  await offline.refresh(async () => ({ ...sample(), digest: "d2" }), true);
  const third = disk!.get("data")!.values().next().value;
  assert.equal(third.digest, "d2");
  assert.notDeepEqual([...third.iv], [...first.iv]);
});

test("switched off: all is deleted, also when an answer is on its way", async () => {
  await offline.switchOn(server);
  await offline.load();
  await offline.switchOff();
  assert.equal(disk, null);
  assert.equal(offline.wanted(), false);
  assert.equal(offline.answer("plans"), undefined);
  await offline.switchOn(server);
  let off: Promise<void> | null = null;
  beforeWrite = () => { off = offline.switchOff(); };
  await offline.refresh(async (q) => { await server(q); return { ...sample(), digest: "new" }; }, true);
  await off;
  assert.equal(await offline.info(), null);
});

test("no room: it says so, and is off again without a trace", async () => {
  noRoom = true;
  await assert.rejects(offline.switchOn(server), (e: any) => e.code === "offlineNoRoom");
  assert.equal(offline.wanted(), false);
  noRoom = false;
  assert.equal(await offline.info(), null);
});

test("another brain at this address never gets it", async () => {
  await offline.switchOn(server);
  setBrain("brainB");
  assert.equal(offline.wanted(), false);
  assert.equal(await offline.load(), false);
  setBrain("brainA");
  assert.equal(await offline.load(), true);
  setBrain("brainB");
  await offline.switchOn(server);  // the brain at this address now: nothing of the other one stays
  assert.deepEqual([disk!.get("data")!.size, disk!.get("keys")!.size], [1, 1]);
  setBrain("brainA");
  assert.equal(await offline.load(), false);
});

test("off: what lies here of a brain that had this address goes", async () => {
  await offline.switchOn(server);
  offline.sweep();
  await new Promise((r) => setTimeout(r, 5));
  assert.ok(disk);
  setBrain("brainB");
  offline.sweep();
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(disk, null);
});

test("a day later: the plans and what is late are told as of today", () => {
  const plans = offline.from(sample() as any, "plans", {}, "2026-12-27", 5);
  assert.deepEqual(plans.days.map((d: any) => [d.day, d.today, d.later]), [["2026-12-27", true, false], ["2026-12-26", false, false], ["2026-12-25", false, false]]);
  assert.equal(plans.today, "2026-12-27");
  const empty = offline.from(sample() as any, "plans", {}, "2026-12-30", 5);
  assert.deepEqual([empty.days[0].day, empty.days[0].items.length, empty.days.length], ["2026-12-30", 0, 4]);
  const tasks = offline.from(sample() as any, "tasks", {}, "2026-12-27", 5).tasks;
  assert.deepEqual(tasks.map((x: any) => x.late), ["late", ""]);
});

test("search in what is kept, Turkish letters either way", () => {
  const find = (q: string) => offline.from(sample() as any, "search", { q }, "2026-12-27", 5).results.map((r: any) => r.path);
  assert.deepEqual(find("isik giraffe"), ["notes/a.md"]);
  assert.deepEqual(find("ZEBRA"), ["private/b.md"]);
  assert.deepEqual(find("nothing"), []);
  assert.deepEqual(find("x"), []);
});
