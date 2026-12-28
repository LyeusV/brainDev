// What a device keeps to use without a connection: off by default, encrypted, gone when switched off, everything the page can
// show, only what is new fetched, and shown like the server's own answers.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { disks, local, state } from "./fakeBrowser.mts";

const { setBrain } = await import("../src/lib/browser.ts");
const offline = await import("../src/lib/offline.ts");
const kept = await import("../src/lib/kept.ts");
const { ApiError } = await import("../src/lib/api.ts");

const sha = (data: string) => createHash("sha256").update(data).digest("hex").slice(0, 32);
const day = (d: string, today: string) => ({ day: d, path: `plans/plan-${d}.md`, items: [{ line: 3, text: "item of " + d, done: false, notes: "" }], today: d === today, later: d > today, open: 1 });

// A small server: files, the screens' answers.
let files: Record<string, string>, asked: string[], down = "", part = 2;
const screens: Record<string, any> = {
  plans: { today: "2026-12-26", days: [day("2026-12-26", "2026-12-26"), day("2026-12-27", "2026-12-26"), day("2026-12-25", "2026-12-26")], older: [], openCount: 3, projects: [] },
  tasks: { today: "2026-12-26", statuses: ["inbox", "active"], openCount: 2, projects: [], tasks: [{ path: "tasks/a.md", title: "a", status: "active", due: "2026-12-26", late: "today" }, { path: "tasks/b.md", title: "b", status: "inbox", due: "", late: "" }] },
  usage: { sessionStart: { chars: 5 } }, graph: { nodes: ["giraffe"] } };
const listed = () => Object.entries(files).map(([path, text], n) => [path, text.length, n + 1, /exe$/.test(path) ? "" : sha(text), text.split("\n")[0]]);
const server = {
  panel: async (name: string, query: Record<string, string>) => {
    asked.push(name + (query.have ? "?have" : ""));
    if (down === name) throw new ApiError("network");
    if (name !== "offline") { if (!screens[name]) throw new ApiError("notFound", "", 404); return screens[name]; }
    const digest = sha(JSON.stringify(files));
    return query.have === digest ? { digest, same: true } : { digest, files: listed(), folders: ["attachments", "notes", "notes/deep", "private"] };
  },
  texts: async (paths: string[]) => {
    asked.push("texts:" + paths.length);
    if (down === "texts" && asked.filter((x) => x.startsWith("texts")).length > 1) throw new ApiError("network");
    return { texts: Object.fromEntries(paths.slice(0, part).filter((p) => files[p] !== undefined).map((p) => [p, { text: files[p], hash: "h" + files[p].length, content: sha(files[p]) }])), left: paths.slice(part) };
  },
  raw: async (path: string) => { asked.push("raw:" + path); if (down === "raw") throw new ApiError("network"); return new TextEncoder().encode(files[path]) as Uint8Array<ArrayBuffer>; },
};
const rows = () => [...(disks.get(offline.DB)?.stores.get("rows") ?? new Map()).entries()];
beforeEach(async () => {
  local.clear(); Object.assign(state, { full: false, noRoom: false, beforeWrite: null }); asked = []; down = ""; offline.letGo(); setBrain("brainA");
  files = { "notes/a.md": "Işık giraffe text", "notes/deep/b.md": "see ![[shot.png]]", "private/c.md": "secret zebra", "attachments/shot.png": "PNG", "notes/deep/shot.png": "other", "resources/setup.exe": "MZ" };
  await offline.switchOff();
});

test("off by default: nothing is asked for, nothing is written", async () => {
  await offline.refresh(server, true);
  assert.deepEqual([offline.wanted(), asked.length, await offline.load(), await offline.info(), disks.size], [false, 0, false, null, 0]);
});

test("on: everything is here, without a readable text, and read back without the server", async () => {
  await offline.switchOn(server);
  const key = [...disks.get(offline.DB)!.stores.get("keys")!.values()][0];
  assert.equal(key.key.extractable, false);
  await assert.rejects(crypto.subtle.exportKey("raw", key.key));
  const bytes = rows().map(([id, r]) => id + Buffer.from(r.box).toString("latin1") + JSON.stringify({ ...r, box: 0 })).join() + JSON.stringify([...local]);
  for (const word of ["giraffe", "zebra", "notes/a.md", "item of"]) assert.ok(!bytes.includes(word), word);
  assert.deepEqual([(await offline.info())!.files, (await offline.info())!.missing], [5, 0]);
  assert.equal(await offline.load(), true);
  const c = await offline.answer("notes", { path: "private/c.md" });
  assert.deepEqual([c.text, c.title, c.private, c.kept > 0], ["secret zebra", "c", true, true]);
  assert.deepEqual((await offline.answer("notes")).notes.map((n: any) => [n.path, n.folder, n.preview]).at(1), ["notes/deep/b.md", "notes/deep", "see ![[shot.png]]"]);
  assert.equal(await offline.answer("notes", { path: "constructor" }), undefined);
  assert.equal((await offline.answer("usage")).sessionStart.chars, 5);
  assert.equal(await offline.answer("memory"), undefined);
  const deep = await offline.answer("files", { path: "notes" });
  assert.deepEqual(deep.entries.map((e: any) => [e.name, e.dir, e.count]), [["deep", true, 2], ["a.md", false, 0]]);
  assert.equal((await offline.answer("files", { path: "notes/a.md" })).text, "Işık giraffe text");
  assert.equal((await offline.answer("files", { name: "shot.png", from: "notes/deep/b.md" })).path, "notes/deep/shot.png");
  assert.equal((await offline.answer("files", { name: "shot.png", from: "notes/a.md" })).path, "attachments/shot.png");
  assert.equal(await offline.answer("files", { path: "nowhere" }), undefined);
});

test("only what is new is fetched; what is gone goes; a renamed file is not fetched again", async () => {
  await offline.switchOn(server);
  asked = [];
  await offline.refresh(server, true);
  assert.deepEqual(asked, ["offline?have"]);
  await offline.refresh(server);  // not again so soon
  assert.equal(asked.length, 1);
  files = { ...files, "notes/new.md": "new", "notes/renamed.md": files["notes/a.md"] };
  delete files["notes/a.md"]; delete files["private/c.md"];
  asked = [];
  await offline.refresh(server, true);
  assert.deepEqual(asked.filter((x) => /texts|raw/.test(x)), ["texts:1"]);
  await offline.load();
  assert.equal((await offline.answer("notes", { path: "notes/renamed.md" })).text, "Işık giraffe text");
  assert.ok(!rows().some(([id]) => id.includes(sha("secret zebra"))));
});

test("cut off in the middle: the old copy still answers, the next look goes on where it stopped", async () => {
  await offline.switchOn(server);
  for (let n = 0; n < 6; n++) files[`notes/n${n}.md`] = "text " + n;
  down = "texts"; asked = [];
  await assert.rejects(offline.refresh(server, true));
  await offline.load();
  assert.equal((await offline.answer("notes")).notes.length, 3);
  down = ""; asked = [];
  await offline.refresh(server, true);
  assert.equal(asked.find((x) => x.startsWith("texts")), "texts:4");
  await offline.load();
  assert.equal((await offline.answer("notes", { path: "notes/n5.md" })).text, "text 5");
  files["attachments/late.png"] = "late"; down = "raw";
  await assert.rejects(offline.refresh(server, true));
  assert.equal((await offline.info())!.missing, 1);
  down = "";
  await offline.refresh(server, true);
  assert.equal((await offline.info())!.missing, 0);
});

test("what this device changed itself is in its copy at once, also when an older answer is on its way", async () => {
  await offline.switchOn(server);
  await offline.patch("notes/a.md", { text: "mine", hash: "h2" });
  await offline.patch("private/c.md", null);
  await offline.keepAnswer("tasks", { ...screens.tasks, tasks: [] });
  await offline.load();
  assert.deepEqual([(await offline.answer("notes", { path: "notes/a.md" })).text, await offline.answer("notes", { path: "private/c.md" }), (await offline.answer("tasks")).tasks], ["mine", undefined, []]);
  let done: Promise<any> | null = null;
  const slow = { ...server, texts: async (paths: string[]) => { const out = await server.texts(paths); done ??= offline.patch("notes/deep/b.md", { text: "typed meanwhile", hash: "h3" }); return out; },
    panel: async (name: string, query: any) => { const out = await server.panel(name, query); if (name === "tasks") await offline.keepAnswer("tasks", { ...screens.tasks, tasks: [], newer: true }); return out; } };
  files["notes/x.md"] = "x"; files["notes/deep/b.md"] = "older";
  await offline.refresh(slow, true); await done;
  await offline.load();
  assert.deepEqual([(await offline.answer("notes", { path: "notes/deep/b.md" })).text, (await offline.answer("tasks")).newer, (await offline.answer("notes", { path: "notes/a.md" })).text], ["typed meanwhile", true, files["notes/a.md"]]);
  files["notes/deep/b.md"] = "typed meanwhile";
  await offline.refresh(server, true);
  assert.equal((await offline.info())!.missing, 0);
});

test("a text saved while pictures come stays in the copy", async () => {
  await offline.switchOn(server);
  files["attachments/new.png"] = "new";
  await offline.refresh({ ...server, raw: async (path: string) => { await offline.patch("notes/a.md", { text: "saved just now", hash: "h9" }); return server.raw(path); } }, true);
  await offline.load();
  assert.equal((await offline.answer("notes", { path: "notes/a.md" }))?.text, "saved just now");
  assert.equal((await offline.info())!.missing, 0);
});

test("switched off: all is deleted, also when an answer is on its way", async () => {
  await offline.switchOn(server);
  await offline.load();
  await offline.switchOff();
  assert.deepEqual([disks.size, offline.wanted(), await offline.answer("plans")], [0, false, undefined]);
  await offline.switchOn(server);
  files["notes/x.md"] = "x";
  let off: Promise<void> | null = null;
  state.beforeWrite = () => { off ??= offline.switchOff(); };
  await offline.refresh(server, true);
  await off;
  assert.equal(await offline.info(), null);
  assert.equal(rows().length, 0);
});

test("no room: it says so, and is off again without a trace", async () => {
  state.noRoom = true;
  await assert.rejects(offline.switchOn(server), (e: any) => e.code === "offlineNoRoom");
  assert.deepEqual([offline.wanted(), disks.size], [false, 0]);
});

test("another brain at this address never gets it", async () => {
  await offline.switchOn(server);
  setBrain("brainB");
  assert.deepEqual([offline.wanted(), await offline.load()], [false, false]);
  setBrain("brainA");
  assert.equal(await offline.load(), true);
  setBrain("brainB");
  await offline.switchOn(server);  // the brain at this address now: nothing of the other one stays
  assert.equal(disks.get(offline.DB)!.stores.get("keys")!.size, 1);
  setBrain("brainA");
  assert.equal(await offline.load(), false);
});

test("off: what lies here of a brain that had this address goes", async () => {
  await offline.switchOn(server);
  offline.sweep();
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(disks.size, 1);
  setBrain("brainB");
  offline.sweep();
  await new Promise((r) => setTimeout(r, 5));
  assert.equal(disks.size, 0);
});

test("a day later: the plans and what is late are told as of today", () => {
  const plans = kept.plansOn(screens.plans, "2026-12-27");
  assert.deepEqual(plans.days.map((d: any) => [d.day, d.today, d.later]), [["2026-12-27", true, false], ["2026-12-26", false, false], ["2026-12-25", false, false]]);
  assert.equal(plans.today, "2026-12-27");
  const empty = kept.plansOn(screens.plans, "2026-12-30");
  assert.deepEqual([empty.days[0].day, empty.days[0].items.length, empty.days.length], ["2026-12-30", 0, 4]);
  assert.deepEqual(kept.tasksOn(screens.tasks, "2026-12-27").tasks.map((x: any) => x.late), ["late", ""]);
});

test("search in what is kept, Turkish letters either way", async () => {
  await offline.switchOn(server);
  await offline.load();
  const find = async (q: string) => (await offline.answer("search", { q })).results.map((r: any) => r.path);
  assert.deepEqual([await find("isik giraffe"), await find("ZEBRA"), await find("nothing"), await find("x")], [["notes/a.md"], ["private/c.md"], [], []]);
});
