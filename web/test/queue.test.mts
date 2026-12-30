// The way of a typed text to the server: it leaves this browser only when it has arrived, and arrives once.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { disks, local as store, state } from "./fakeBrowser.mts";

// A small server: answers as told, does a create or capture once per id, checks the hash of a save.
type Call = { path: string; body: any };
let there = new Map<string, string>(), cut = [0, 0], part = 0;  // the pieces the server has; from and up to which of them are cut off
let wrong = "", busy = "";  // the text the server fails on; the one whose file is held
let calls: Call[], mode: "ok" | "down" | "lost" | number, made: Map<string, any>, notes: Map<string, string>;
(globalThis as any).fetch = async (path: string, init: any) => {
  if (mode === "down") throw new TypeError("no network");
  const body = typeof init?.body === "string" ? JSON.parse(init.body) : null;
  calls.push({ path, body });
  const answer = (status: number, data: any) => {
    if (mode === "lost") throw new TypeError("the answer was lost");
    return new Response(JSON.stringify(data), { status });
  };
  if (path === "/api/status") return answer(200, { csrf: "new" });
  if (path.startsWith("/api/capture/part")) {  // as runtime/web/parts.py
    if (part++ >= cut[0] && part <= cut[1]) throw new TypeError("cut off");
    const q = new URL(path, "http://x").searchParams, id = q.get("id")!, here = there.get(id) ?? "";
    if (Number(q.get("at")) === here.length) there.set(id, here + (await (init.body as Blob).text()));
    return answer(200, { have: there.get(id)!.length });
  }
  if (busy && body?.text === busy) return answer(503, { error: "busy" });
  if (wrong && body?.text === wrong) return answer(500, { error: "serverError" });
  if (path === "/api/panel/edit") return answer(200, { panels: [] });
  if (path.startsWith("/api/files/attach")) { made.set(new URL(path, "http://x").searchParams.get("id")!, "p.png"); return answer(200, { name: "p.png" }); }
  if (path.startsWith("/api/notes?")) {
    const p = new URL(path, "http://x").searchParams.get("path")!;
    return notes.has(p) ? answer(200, { path: p, text: notes.get(p), hash: "h:" + notes.get(p) }) : answer(404, { error: "notFound" });
  }
  if (path === "/api/plans/add" || path === "/api/tasks/addTask") { made.set(body.id, body.text ?? body.title); return answer(200, { days: [...made.values()] }); }
  if (typeof mode === "number") return answer(mode, { error: mode === 400 ? "tooLong" : mode === 403 ? "badCsrf" : "serverError" });
  if (path === "/api/capture/add") {
    if (!made.has(body.id) && body.files?.some((f: any) => there.get(f.id)?.length !== f.size)) return answer(409, { error: "partsMissing" });
    if (!made.has(body.id)) made.set(body.id, `inbox/${made.size}.md`);
    return answer(200, { saved: made.get(body.id) });
  }
  if (path === "/api/notes/create") {
    if (!made.has(body.id)) { made.set(body.id, `notes/${made.size}.md`); notes.set(made.get(body.id), body.text); }
    const p = made.get(body.id);
    return answer(200, { path: p, text: notes.get(p), hash: "h:" + notes.get(p) });
  }
  if (path.startsWith("/api/files/")) return answer(404, { error: "notFound" });
  if (body.hash !== "h:" + notes.get(body.path)) return answer(409, { error: "changedMeanwhile" });
  notes.set(body.path, body.text);
  return answer(200, { path: body.path, text: body.text, hash: "h:" + body.text });
};

const { capture, chain, drop, flush, hold, sweepLine, isWaiting, landedAt, onArrived, pending, putBack, again, take, waitingPath } = await import("../src/lib/queue.ts");
const drafts = await import("../src/lib/drafts.ts");
const browser = await import("../src/lib/browser.ts");
let brains = 0;
const nextBrain = () => { browser.setBrain(`brain${++brains}`); return brains; };  // another brain at the same address
nextBrain();
const { resend, stuck } = await import("../src/lib/resend.ts");
const api = await import("../src/lib/api.ts");
const { Writer } = await import("../src/lib/saver.ts");
const { putIn, addLater, sendPicture } = await import("../src/lib/pictures.ts");
const { onScreen } = drafts;
const item = (text: string) => ({ kind: "capture" as const, text, note: "", target: "inbox" });

const without = (on: boolean) => (on ? browser.set(browser.ours("offlineRead"), "1") : browser.remove(browser.ours("offlineRead")));  // Settings: use without a connection
beforeEach(() => { store.clear(); disks.clear(); state.full = state.noRoom = false; wrong = ""; cut = [0, 0]; part = 0; there = new Map(); calls = []; mode = "ok"; made = new Map(); notes = new Map(); });

test("offline captures wait and go once when the server is there", async () => {
  mode = "down";
  assert.deepEqual(await capture(item("one")), { queued: true });
  assert.deepEqual(await capture(item("two")), { queued: true });
  assert.equal(await flush(), 0);
  assert.equal(pending().length, 2);
  mode = "ok";
  assert.equal(await flush(), 2);
  assert.deepEqual(calls.map((c) => c.body.text), ["one", "two"]);
  assert.equal(pending().length, 0);
  assert.equal(await flush(), 0);
});

test("an answer that was lost does not make a second note", async () => {
  mode = "lost";
  await capture(item("one"));
  assert.equal(made.size, 1);
  mode = "ok";
  await flush();
  assert.equal(made.size, 1);
  assert.equal(pending().length, 0);
});

test("login ran out, server error or restart: nothing is dropped", async () => {
  for (const status of [401, 403, 429, 503, 502]) {
    mode = status;
    assert.deepEqual(await capture(item("s" + status)), { queued: true });
    assert.equal(await flush(), 0);
  }
  assert.equal(pending().length, 5);
});

test("a new token is asked for once when the server was restarted", async () => {
  mode = 403;
  await capture(item("x"));
  assert.deepEqual(calls.map((c) => c.path), ["/api/capture/add", "/api/status", "/api/capture/add"]);  // still refused: no loop
});

test("refused for good: it stays, marked, and the ones behind it go", async () => {
  mode = "down";
  await capture(item("bad"));
  mode = 400;
  await flush();
  assert.equal(pending()[0].refused, "tooLong");
  mode = "down";
  await capture(item("good"));
  mode = "ok";
  assert.equal(await flush(), 1);
  assert.deepEqual(pending().map((x) => x.text), ["bad"]);
});

test("one the server fails on does not hold up the ones behind it; it goes when the user asks", async () => {
  mode = "down";
  for (const x of ["a", "bad", "c"]) await capture(item(x));
  mode = "ok"; wrong = "bad";
  assert.equal(await flush(), 2);
  assert.deepEqual(pending().map((x) => [x.text, x.refused]), [["bad", "serverError"]]);
  assert.equal(await flush(), 0);  // not again by itself
  assert.deepEqual(await capture(item("d")), { saved: "inbox/2.md" });
  wrong = "";
  assert.equal(await again(pending()[0].id), 1);
  assert.equal(pending().length, 0);
  assert.equal(calls.filter((c) => c.body.text === "bad").length, 2);
});

test("a plan item and a task wait like the others, and an answer that was lost adds nothing twice", async () => {
  mode = "lost";
  assert.deepEqual(await capture({ kind: "plan", text: "run", note: "", target: "2026-12-24" }), { queued: true });
  assert.deepEqual(await capture({ kind: "task", text: "ship", note: "", target: "" }), { queued: true });
  mode = "ok";
  assert.equal(await flush(), 2);
  assert.deepEqual([...made.values()], ["run", "ship"]);
  assert.deepEqual(calls.at(-2)!.body.day, "2026-12-24");
  assert.deepEqual((await capture({ kind: "task", text: "x", note: "", target: "" })).out, { days: ["run", "ship", "x"] });
});

test("taken back to edit: it is not sent any more; one that arrived meanwhile is not given back", async () => {
  mode = "down";
  await capture(item("a")); await capture(item("b"));
  const [a, b] = pending();
  assert.equal((await take(a.id))?.text, "a");
  mode = "ok";
  const going = flush();
  assert.equal(await take(b.id), null);
  await going;
  assert.deepEqual([...made.keys()], [b.id]);
});

test("a server that does not answer ends the wait", async () => {
  const real = globalThis.fetch, { api } = await import("../src/lib/api.ts");
  (globalThis as any).fetch = (_: string, init: any) => new Promise((_ok, no) => init.signal.addEventListener("abort", () => no(new Error("aborted"))));
  try { await assert.rejects(api.panel("notes", {}, 20), { code: "network" }); } finally { globalThis.fetch = real; }
});

test("two flushes at once send each text once", async () => {
  mode = "down";
  for (const x of ["a", "b", "c"]) await capture(item(x));
  mode = "ok";
  await Promise.all([flush(), flush(), flush()]);
  assert.deepEqual(calls.map((c) => c.body.text), ["a", "b", "c"]);
});

test("no room in the browser: the caller hears it", async () => {
  mode = "down"; state.full = true;
  await assert.rejects(capture(item("x")));
});

test("the waiting list of an older version is still sent", async () => {
  store.set("brainWeb.captureQueue", JSON.stringify([{ text: "old", note: "", target: "private", at: "2026-12-20T10:00:00.000Z" }]));
  nextBrain();
  assert.equal(await flush(), 1);
  assert.equal(calls[0].body.text, "old");
  assert.match(calls[0].body.id, /^[0-9A-Za-z-]{8,64}$/);
});

test("two brains at one address: neither gets the other's texts", async () => {
  const first = nextBrain();
  notes.set("memory/soul.md", "same in both");
  mode = "down";
  await capture({ kind: "note", text: "private words of the first", note: "", target: "private" });
  drafts.keep("notes:memory/soul.md", { text: "soul of the first", hash: "h:same in both" });
  nextBrain(); mode = "ok";
  assert.deepEqual([await flush(), await resend(), notes.get("memory/soul.md"), calls.length], [0, 0, "same in both", 0]);
  browser.setBrain(`brain${first}`);
  assert.deepEqual([await flush(), await resend(), notes.get("memory/soul.md")], [1, 1, "soul of the first"]);
  // the page is open, the server at its address is another brain's now: a new CSRF token does not come from there
  const real = globalThis.fetch; let told = 0;
  api.onOther(() => told++);
  (globalThis as any).fetch = async (path: string) => new Response(JSON.stringify(path === "/api/status" ? { csrf: "b", brainId: "another" } : { error: "badCsrf" }),
    { status: path === "/api/status" ? 200 : 403 });
  try { assert.deepEqual(await capture(item("mine")), { queued: true }); } finally { globalThis.fetch = real; }
  assert.deepEqual([told, pending().length], [1, 1]);
});

test("no room in the browser: a draft lives in this tab, is sent, and the page knows it is only here", async () => {
  notes.set("notes/full.md", "old");
  state.full = true;
  assert.equal(drafts.keep("notes:notes/full.md", { text: "typed", hash: "h:old" }), false);
  assert.deepEqual([drafts.stored("notes:notes/full.md"), browser.onlyHere(), drafts.kept("notes:notes/full.md")?.text], [false, true, "typed"]);
  assert.equal(await resend(), 1);
  assert.deepEqual([notes.get("notes/full.md"), browser.onlyHere(), drafts.allKept("").length], ["typed", false, 0]);
  drafts.keep("notes:notes/full.md", { text: "again", hash: "" });
  state.full = false;
  drafts.keep("notes:notes/full.md", { text: "again, with room", hash: "" });
  assert.deepEqual([drafts.stored("notes:notes/full.md"), browser.onlyHere()], [true, false]);
});

test("a quick note made with less text gets the rest; one changed since is not written over", async () => {
  const note = (id: string, text: string) => ({ kind: "note" as const, id, text, note: "", target: "notes" });
  mode = "lost";
  await capture(note("idididid-1", "Mil"));
  await capture(note("idididid-1", "Milk and bread"));
  mode = "ok";
  await flush();
  assert.deepEqual([...notes.values()], ["Milk and bread"]);
  mode = "lost";
  await capture(note("idididid-2", "Tea"));
  notes.set(made.get("idididid-2"), "Changed on the PC");
  await capture(note("idididid-2", "Tea and sugar"));
  mode = "ok";
  await flush();
  assert.deepEqual([...notes.values()], ["Milk and bread", "Changed on the PC", "Tea and sugar"]);
});

test("kept edits are sent again, never over a newer text, and not while they are on the screen", async () => {
  notes.set("notes/a.md", "old"); notes.set("notes/b.md", "old"); notes.set("notes/c.md", "old");
  drafts.keep("notes:notes/a.md", { text: "mine a", hash: "h:old" });
  drafts.keep("notes:notes/b.md", { text: "mine b", hash: "h:older" });
  drafts.keep("notes:notes/c.md", { text: "mine c", hash: "h:old" });
  onScreen("notes:notes/c.md", true);
  mode = "down";
  assert.equal(await resend(), 0);
  mode = "ok";
  assert.equal(await resend(), 1);
  assert.deepEqual([...notes.values()], ["mine a", "old", "old"]);
  assert.deepEqual(drafts.allKept("notes:").map((d) => d.draft.text).sort(), ["mine b", "mine c"]);
});

test("the text of a file that is gone becomes a note", async () => {
  drafts.keep("files:resources/gone.txt", { text: "typed into it", hash: "h:x" });
  drafts.keep("files:projects/Private/gone.md", { text: "typed in private", hash: "h:x" });
  assert.equal(await resend(), 2);
  assert.deepEqual(calls.filter((c) => c.path === "/api/notes/create").map((c) => [c.body.folder, c.body.text]).sort(),
    [["notes", "typed into it"], ["private", "typed in private"]]);
  assert.equal(drafts.allKept("files:").length, 0);
});

// Another tab's entry, as it writes it.
const other = (name: string, tab: string, d: any) => store.set(`${browser.ours("draft.")}${name}\n${tab}`, JSON.stringify({ at: 1, ...d }));

test("two tabs on one note: each keeps its own text; a closed tab's text is taken over or sent", async () => {
  onScreen("notes:notes/c.md", false);
  let held: { name: string }[] = [{ name: "brainWeb.tab.B" }];
  const was = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { locks: { query: async () => ({ held }), request: async (_: string, job: any) => job() } } });
  try {
    notes.set("notes/t.md", "old");
    other("notes:notes/t.md", "B", { text: "of B", hash: "h:old" });
    assert.equal(await resend(), 0);  // B lives
    assert.equal(drafts.adopt("notes:notes/t.md"), null);
    drafts.keep("notes:notes/t.md", { text: "mine", hash: "h:old" });
    drafts.forget("notes:notes/t.md");
    assert.equal(drafts.allKept("notes:")[0].draft.text, "of B");  // not touched by this tab
    held = [];  // B was closed
    assert.equal(drafts.adopt("notes:notes/t.md"), null);  // not looked again yet
    await drafts.lookAround();
    assert.equal(drafts.adopt("notes:notes/t.md")?.text, "of B");
    assert.equal(drafts.kept("notes:notes/t.md")?.hash, "h:old");
    assert.equal(drafts.allKept("notes:").length, 1);
    other("notes:notes/t.md", "C", { text: "of C", hash: "h:older" });
    assert.equal(await resend(), 1);  // mine arrives, C's was written on another version: it stays for the user
    assert.deepEqual([notes.get("notes/t.md"), drafts.allKept("notes:").map((d) => d.draft.text)], ["of B", ["of C"]]);
    const before = calls.length;
    await resend();
    assert.equal(calls.length, before);  // not asked again every half minute
    store.clear();
    store.set("brainWeb.draft.form:task", JSON.stringify({ text: "from an older version", at: 1 }));
    nextBrain();
    assert.equal(drafts.adopt("form:task")?.text, "from an older version");
    assert.deepEqual([...store.keys()].filter((k) => !k.includes("\n")), []);
  } finally { Object.defineProperty(globalThis, "navigator", was!); }
});

test("saves of one note go one after the other, each on the version the last one made", async () => {
  notes.set("notes/a.md", "0");
  const w = new Writer<any>("notes", "notes/a.md", "h:0");
  await Promise.all([w.save("1"), w.save("12"), w.save("123")]);
  assert.deepEqual([notes.get("notes/a.md"), calls.length, w.hash], ["123", 3, "h:123"]);
});

test("a lost answer is no conflict with oneself; another's text still is one", async () => {
  notes.set("notes/a.md", "0");
  const w = new Writer<any>("notes", "notes/a.md", "h:0");
  mode = "lost";
  await assert.rejects(w.save("mine"), { code: "network" });
  assert.equal(notes.get("notes/a.md"), "mine");
  mode = "ok";
  await w.save("mine and more");
  assert.equal(notes.get("notes/a.md"), "mine and more");
  notes.set("notes/a.md", "an agent");
  await assert.rejects(w.save("mine and more!"), { code: "changedMeanwhile" });
  assert.equal(notes.get("notes/a.md"), "an agent");
});

test("a picture that arrives late goes where it was pasted, also into a note that is closed", async () => {
  assert.equal(putIn("ab", "ab", 1, "X"), "aXb");
  assert.equal(putIn("other", "ab", 1, "X"), "other\nX");
  notes.set("notes/a.md", "ab"); notes.set("notes/b.md", "ab");
  await addLater("notes", "notes/a.md", "X", (t) => putIn(t, "ab", 1, "X"));
  drafts.keep("notes:notes/b.md", { text: "ab, not sent", hash: "h:ab" });
  await addLater("notes", "notes/b.md", "X", (t) => putIn(t, "ab", 1, "X"));
  assert.deepEqual([notes.get("notes/a.md"), notes.get("notes/b.md"), drafts.kept("notes:notes/b.md")?.text], ["aXb", "ab", "ab, not sent\nX"]);
  await addLater("notes", "private/gone.md", "![[p.png]]\n", (t) => t);  // deleted meanwhile
  assert.equal(calls.at(-1)!.body.folder, "private");
  assert.equal(calls.at(-1)!.body.text, "![[p.png]]\n[[gone]]\n");
});

test("a picture pasted without a connection: the note names it at once, it is sent later under that name", async () => {
  without(true);
  mode = "down";
  const text = await sendPicture(new File(["x"], "p.jpeg", { type: "image/jpeg" }), true), name = text.slice(3, -2);
  assert.match(name, /^image-\d{4}-\d\d-\d\d-\d{6}-[0-9a-z]{6}\.jpeg$/);
  assert.equal(await flush(), 0);
  mode = "ok";
  assert.equal(await flush(), 1);
  const sent = new URL(calls.at(-1)!.path, "http://x").searchParams;
  assert.deepEqual([sent.get("as"), sent.get("private"), sent.get("id") + ".jpeg"], [name, "1", name]);
  await new Promise((r) => setTimeout(r, 20));
  assert.equal([...disks.values()].reduce((n, d) => n + d.stores.get("rows")!.size, 0), 0);  // its content is gone from here
});

test("a form typed on an older version: only what the user changed, both notes stay", () => {
  const was = { title: "a", notes: "one", date: "1" };
  assert.deepEqual(drafts.merge(was, { ...was, title: "b" }, { ...was, date: "2" }), { form: { title: "b", notes: "one", date: "2" }, both: false });
  assert.deepEqual(drafts.merge(was, { ...was, notes: "one\nmine" }, { ...was, notes: "one\ntheirs" }).form.notes, "one\ntheirs\nmine");
  assert.deepEqual(drafts.merge(was, { ...was, notes: "mine" }, { ...was, notes: "theirs" }), { form: { ...was, notes: "mine\n\ntheirs" }, both: true });
});

test("a kept text goes on, asks, or is done", () => {
  const d = { text: "mine", hash: "1", at: 0 };
  assert.equal(drafts.compare(null, "x", "1"), "none");
  assert.equal(drafts.compare(d, "mine", "2"), "none");
  assert.equal(drafts.compare(d, "old", "1"), "goOn");
  assert.equal(drafts.compare(d, "newer", "2"), "ask");
});

// ---- changes on changes ----
const act = (panel: string, action: string, body: any, text = "x") => capture({ kind: "act", panel, action, body, text, note: "", target: "" });
const real = globalThis.fetch;
/** A server with tasks that have versions and a plan; each op is done once. */
function board() {
  const tasks = new Map<string, any>(), done = new Map<string, any>(), log: string[] = [];
  let version = 0;
  (globalThis as any).fetch = async (path: string, init: any) => {
    if (mode === "down") throw new TypeError("no network");
    const body = JSON.parse(init.body), answer = (status: number, data: any) => { if (mode === "lost") throw new TypeError("lost"); return new Response(JSON.stringify(data), { status }); };
    if (path === "/api/files/attach") return answer(200, {});
    if (done.has(body.op)) return answer(200, { ...done.get(body.op), again: true });
    log.push(path.slice(5));
    if (path === "/api/notes/create") { const made = { path: `notes/n${++version}.md`, text: body.text, hash: "h" + version }; done.set(body.op ?? body.id, made); return answer(200, made); }
    if (path === "/api/tasks/addTask") { const t = { path: `tasks/t${++version}.md`, hash: "h" + version, title: body.title }; tasks.set(t.path, t); done.set(body.op, { made: { ...t } }); return answer(200, { made: t }); }
    const t = tasks.get(body.path);
    if (!t) return answer(404, { error: "notFound" });
    if (t.hash !== body.hash) return answer(409, { error: "changedMeanwhile" });
    Object.assign(t, body, { hash: "h" + ++version });
    delete (t as any).op;
    if (path === "/api/tasks/trashTask") tasks.delete(t.path);
    done.set(body.op, { made: { path: t.path, hash: t.hash } });
    return answer(200, { made: { path: t.path, hash: t.hash } });
  };
  return { tasks, log, end: () => { globalThis.fetch = real; } };
}

test("a task made here and changed twice before the server has seen it: the changes go to the task it became", async () => {
  const b = board();
  try {
    mode = "down";
    await act("tasks", "addTask", { title: "job" });
    const path = waitingPath("tasks", pending()[0].id);
    assert.ok(isWaiting(path));
    await act("tasks", "editTask", { path, hash: "", due: "2026-12-30" });
    await act("tasks", "moveTask", { path, hash: "", status: "active" });
    mode = "lost";
    await flush(); await flush();
    mode = "ok";
    await flush();
    assert.equal(pending().length, 0);
    assert.deepEqual([...b.tasks.values()].map((t) => [t.title, t.due, t.status]), [["job", "2026-12-30", "active"]]);
    assert.equal(b.log.filter((x) => x === "tasks/addTask").length, 1);
  } finally { b.end(); }
});

test("a change of a thing that changed elsewhere is refused, holds back what stands on it, and nothing else", async () => {
  without(true);
  const b = board();
  try {
    await act("tasks", "addTask", { title: "a" }); await act("tasks", "addTask", { title: "b" });
    const [one, two] = [...b.tasks.values()].map((t) => ({ path: t.path, hash: t.hash }));
    b.tasks.get(one.path).hash = "agent";
    mode = "down";
    await act("tasks", "moveTask", { ...one, status: "done" }); await act("tasks", "trashTask", { ...one });
    await act("tasks", "moveTask", { ...two, status: "done" });
    mode = "ok";
    assert.equal(await flush(), 1);
    assert.deepEqual(pending().map((x) => [x.action, x.refused]), [["moveTask", "changedMeanwhile"], ["trashTask", undefined]]);
    assert.equal(chain(pending()[0].id).length, 2);
    assert.equal(await again(pending()[0].id, { hash: "agent" }), 2);  // the user wants it all the same
    assert.deepEqual([...b.tasks.keys()], [two.path]);
  } finally { b.end(); }
});

test("made here and deleted again before it was sent: nothing goes out; Undo brings it back", async () => {
  without(true);
  hold(true);
  await act("tasks", "addTask", { title: "never" }, "never");
  await act("plans", "add", { text: "milk", day: "2026-12-27" });
  const [task, item] = pending(), path = waitingPath("tasks", task.id);
  await act("tasks", "editTask", { path, hash: "", due: "2026-12-30" });
  const r = await act("tasks", "trashTask", { path, hash: "" });
  assert.deepEqual(r.dropped?.map((x) => x.action), ["addTask", "editTask"]);
  await act("plans", "setDone", { of: item.id, day: "2026-12-27", line: -1, text: "milk", done: true });
  assert.equal((await act("plans", "deleteItem", { of: pending().at(-1)!.id, day: "2026-12-27", line: -1, text: "milk" })).dropped?.length, 2);
  assert.deepEqual([pending().length, calls.length], [0, 0]);
  putBack(r.dropped!);
  assert.equal(pending().length, 2);
  hold(false); mode = "lost";
  await flush();  // it may have arrived: a delete has to go too
  mode = "down";
  assert.equal((await act("tasks", "trashTask", { path, hash: "" })).queued, true);
});

test("a note typed on while it waits: the text goes to the note it became, also from another tab", async () => {
  mode = "down";
  await capture({ kind: "note", text: "first", note: "", target: "notes", id: "aaaaaaaa-1" });
  const path = waitingPath("notes", "aaaaaaaa-1");
  drafts.keep("notes:" + path, { text: "first and second", hash: "" });
  store.set(`${browser.ours("draft.")}notes:${path}\nT`, JSON.stringify({ text: "of T", hash: "", at: 1 }));
  assert.equal(await resend(), 0);
  let told: any = null;
  const stop = onArrived((x, _, made) => { told = [x.id, made]; });
  mode = "ok";
  await flush();
  stop();
  const made = landedAt(path)!;
  assert.deepEqual(told, ["aaaaaaaa-1", { path: "notes/0.md", hash: "h:first" }]);
  assert.deepEqual([made.path, drafts.kept("notes:notes/0.md")], ["notes/0.md", { ...drafts.kept("notes:notes/0.md"), text: "first and second", hash: "h:first" }]);
  assert.equal(drafts.allKept("notes:notes/0.md").length, 2);
  store.delete(`${browser.ours("draft.")}notes:notes/0.md\nT`);
  drafts.keep("notes:" + path, { text: "typed late in a tab that did not know", hash: "" });
  drafts.forget("notes:notes/0.md");
  await resend();
  assert.equal(notes.get("notes/0.md"), "typed late in a tab that did not know");
});

test("a long text from the browser's database is told whole when it has arrived", async () => {
  without(true);
  mode = "down";
  const long = "word ".repeat(200), told: string[] = [];
  const setItem = localStorage.setItem;
  localStorage.setItem = (k: string, v: string) => { if (v.length > 600) throw new Error("QuotaExceededError"); setItem(k, v); };
  try {
    await capture({ kind: "note", text: long, note: "", target: "notes", id: "cccccccc-1" });
    assert.deepEqual(pending().map((x) => [x.text.length, x.big]), [[200, true]]);
    mode = "ok";
    const stop = onArrived((x) => { told.push(x.text); });
    await flush();
    stop();
  } finally { localStorage.setItem = setItem; }
  assert.deepEqual([told, pending().length], [[long], 0]);
  await new Promise((r) => setTimeout(r, 50));
  assert.equal([...disks].find(([n]) => n.startsWith("brainLine@"))![1].stores.get("rows")!.size, 0);
});

test("files and long texts wait in the browser's database; one it lost says so", async () => {
  without(true);
  mode = "down";
  await capture({ kind: "file", text: "a.pdf", note: "", target: "inbox", id: "file-0001" }, new File(["PDF bytes"], "a.pdf"));
  state.full = true;
  await assert.rejects(act("plans", "add", { text: "x" }));  // no room at all
  state.full = false;
  assert.deepEqual(pending().map((x) => [x.text, x.big]), [["a.pdf", true]]);
  [...disks].find(([n]) => n.startsWith("brainLine@"))![1].stores.get("rows")!.clear();
  mode = "ok";
  assert.equal(await flush(), 0);
  assert.equal(pending()[0].refused, "lostHere");
});

test("the line of 0.31 is taken over, once, before what is new", async () => {
  mode = "down";
  await capture(item("new"));
  store.set(browser.ours("captureQueue"), JSON.stringify([{ id: "bbbbbbbb-1", kind: "plan", text: "old", note: "", target: "2026-12-27", at: "2026-12-27T10:00:00Z" }]));
  assert.deepEqual(pending().map((x) => x.text), ["old", "new"]);
  assert.equal(store.has(browser.ours("captureQueue")), false);
  assert.equal(pending().length, 2);
});

test("switched off: new texts wait as before, a change of what is there and a file do not, and nothing is written for them", async () => {
  for (const known of [false, true]) {  // known: the page knows already that the server is away
    mode = "down"; hold(known);
    const act = (panel: string, action: string, body: any) => capture({ kind: "act", panel, action, body, text: "x", note: "", target: "" });
    await assert.rejects(act("plans", "setDone", { day: "2026-12-27", line: 3, text: "milk", done: true }), { code: "network" });
    await assert.rejects(act("notes", "trash", { path: "notes/a.md", hash: "h" }), { code: "network" });
    await assert.rejects(capture({ kind: "file", panel: "files", text: "a.png", note: "", target: "attachments" }, new Blob(["x"])), { code: "network" });
    assert.deepEqual([pending().length, disks.size], [0, 0]);
    assert.deepEqual(await act("plans", "add", { day: "2026-12-27", text: "bread" }), { queued: true });
    assert.deepEqual(await capture(item("typed")), { queued: true });
    assert.equal(pending().length, 2);
    hold(false); mode = "ok";
    await flush();
    assert.equal(pending().length, 0);
  }
});

test("a new note whose answer was lost, and somebody wrote in it: the page's text does not go over that", async () => {
  without(true);
  mode = "lost";
  await capture({ kind: "note", text: "shopping", note: "", target: "notes", id: "aaaaaaaa-9" });
  const path = waitingPath("notes", "aaaaaaaa-9");
  drafts.keep("notes:" + path, { text: "shopping, bread", hash: "" });
  notes.set("notes/0.md", "shopping, and a line of an agent");
  mode = "ok";
  await flush();
  await resend();
  assert.deepEqual(stuck(), [{ panel: "notes", path: "notes/0.md" }]);  // the page says so
  assert.equal(notes.get("notes/0.md"), "shopping, and a line of an agent");
  assert.equal(drafts.kept("notes:notes/0.md")?.text, "shopping, bread");
});

test("a file that waits outlives another brain at the same address, and a tab that starts while it is written", async () => {
  mode = "down";
  const file = (id: string) => capture({ kind: "file", panel: "files", text: id, note: "", target: "inbox", id }, new File(["bytes"], id));
  const first = nextBrain(); without(true);
  await Promise.all([file("file-0002"), sweepLine(), sweepLine()]);
  nextBrain(); without(true);
  await file("file-0003");
  browser.setBrain(`brain${first}`);
  mode = "ok";
  await flush();
  assert.deepEqual(pending(), []);
});

test("one whose file is held there waits; the others go on", async () => {
  without(true);
  mode = "down";
  await capture({ kind: "note", text: "held", note: "", target: "notes" });
  await capture({ kind: "plan", text: "free", note: "", target: "2026-12-27" });
  mode = "ok"; busy = "held";
  assert.equal(await flush(), 1);
  assert.deepEqual(pending().map((x) => [x.text, x.refused]), [["held", undefined]]);
  busy = "";
  assert.equal(await flush(), 1);
});

test("what is added to a day waits behind \"all open to the next day\" when its file is held there; also when nothing else may wait", async () => {
  busy = "held";
  assert.equal((await act("plans", "moveOpen", { day: "2026-12-27", newDay: "2026-12-28", text: "held" }, "all open")).busy, true);  // a part of it may be done
  await capture({ kind: "plan", text: "for today", note: "", target: "2026-12-27" });
  await capture({ kind: "plan", text: "for later", note: "", target: "2026-12-30" });
  assert.deepEqual(pending().map((x) => x.text), ["all open", "for today"]);
  busy = "";
  calls = [];
  mode = "ok"; await flush();
  assert.deepEqual(calls.map((c) => c.path), ["/api/plans/moveOpen", "/api/plans/add"]);
});

test("a change of one row of a panel that is refused does not hold those of the other rows", async () => {
  without(true);
  mode = "down";
  const row = (line: string, text: string) => act("panel", "edit", { path: "panels/a.md", do: "edit", line, from: "", at: 0, of: 1, text }, text);
  await row("- water", "- water 2l"); await row("- water 2l", "- water 3l"); await row("- tea", "- green tea");
  await act("panel", "edit", { path: "panels/a.md", do: "add", heading: "", text: "- new" }, "new");
  wrong = "- water 2l"; mode = "ok";
  await flush();
  assert.deepEqual(pending().map((x) => [x.text, x.refused]), [["- water 2l", "serverError"], ["- water 3l", undefined]]);  // the second one stands on the first
  wrong = "";
});

test("changes of a panel that depend on each other keep their order: the same setting twice, a row that gets the words of another one, a held file", async () => {
  without(true);
  mode = "down";
  const edit = (body: any, text: string) => act("panel", "edit", { path: "panels/a.md", ...body }, text);
  const row = (line: string, text: string) => edit({ do: "edit", line, from: "", at: 0, of: 1, text }, text);
  await edit({ do: "front", key: "remind", value: "10" }, "10"); await edit({ do: "front", key: "order", value: "2" }, "order"); await edit({ do: "front", key: "remind", value: "30" }, "30");
  await row("- a", "- x"); await row("- b", "- a"); await row("- c", "- d");
  const chained = (text: string) => chain(pending().find((x) => x.text === text)!.id).map((x) => x.text);
  assert.deepEqual([chained("10"), chained("- x"), chained("- d")], [["10", "30"], ["- x", "- a"], ["- d"]]);
  busy = "- x"; mode = "ok";
  await flush();  // the file is held: all changes of this panel after it wait, in their order
  assert.deepEqual(pending().map((x) => x.text), ["- x", "- a", "- d"]);
  busy = "";
  await flush();
  assert.deepEqual(pending(), []);
});

const { PIECE, pause } = await import("../src/lib/pieces.ts");
pause.ms = 1;
const film = "0123456789".repeat(PIECE / 4);  // two and a half pieces
const together = (id = "eeeeeeee-1") => [{ kind: "capture" as const, text: "look", note: "", target: "inbox", id,
  files: [{ id: "film-0001", name: "a.mp4", size: film.length }, { id: "note-0001", name: "b.txt", size: 3 }] }, undefined, [new File([film], "a.mp4"), new File(["abc"], "b.txt")]] as const;
const filesDisk = () => [...disks].find(([n]) => n.startsWith("brainFiles@"))?.[1].stores.get("rows")!;
const rows = () => filesDisk()?.size ?? 0;
const settled = () => new Promise((r) => setTimeout(r, 50));

test("a capture with files waits whole and goes as one, from where it was cut off", async () => {
  without(true);
  mode = "down";
  let kept = 0;
  assert.deepEqual(await capture(...together(), () => { kept++; }), { queued: true });
  assert.deepEqual([kept, pending().length, rows()], [1, 1, 4]);
  await sweepLine();
  assert.equal(rows(), 4);
  mode = "ok"; cut = [1, 9]; part = 0;
  await flush();
  assert.deepEqual([pending().length, there.get("film-0001")!.length, made.size], [1, PIECE, 0]);
  calls = []; cut = [0, 0];
  await flush();
  assert.deepEqual([pending().length, made.size, there.get("film-0001") === film, there.get("note-0001")], [0, 1, true, "abc"]);
  assert.deepEqual(calls.map((c) => new URL(c.path, "http://x").searchParams.get("at") ?? c.path), ["/api/capture/add", "0", String(PIECE), String(2 * PIECE), "0", "/api/capture/add"]);
  assert.deepEqual(calls.at(-1)!.body.files, together()[0].files);
  await settled();
  assert.equal(rows(), 0);
});

test("cut off for a moment in the middle: it goes on by itself", async () => {
  cut = [1, 3];
  assert.equal((await capture(...together())).saved, "inbox/0.md");
  assert.equal(there.get("film-0001") === film, true);
});

test("a capture with files whose answer was lost is there once", async () => {
  without(true);
  mode = "lost";
  await capture(...together());
  mode = "ok";
  await flush();
  assert.deepEqual([pending().length, made.size], [0, 1]);
  mode = "lost";  // the same without a line: Save again
  without(false);
  await assert.rejects(capture(...together("eeeeeeee-5")));
  mode = "ok"; calls = [];
  await capture(...together("eeeeeeee-5"));
  assert.deepEqual([made.size, calls.at(-1)!.path], [2, "/api/capture/add"]);
});

test("a page of 0.49 that is still open sees no capture with files, and clears none of its pieces", async () => {
  without(true);
  mode = "down";
  await capture(...together());
  await capture(item("text alone"));
  assert.deepEqual(JSON.parse(store.get(browser.ours("line"))!).map((x: any) => x.text), ["text alone"]);
  assert.equal([...disks].some(([n]) => n.startsWith("brainLine@") && n.includes("/")), false);
  assert.deepEqual(pending().map((x) => x.text).sort(), ["look", "text alone"]);
});

test("the server has cleared the pieces: they are sent once more", async () => {
  without(true);
  const add = globalThis.fetch;
  let cleared = 0;
  (globalThis as any).fetch = (path: string, init: any) => { if (path === "/api/capture/add" && !cleared++) there.clear(); return add(path, init); };
  try { assert.equal((await capture(...together())).saved, "inbox/0.md"); } finally { globalThis.fetch = add; }
  assert.equal(there.get("film-0001") === film, true);
});

test("files that may not wait here: the form keeps them, and Save goes on where it stopped", async () => {
  without(false);
  cut = [1, 9];
  let kept = 0;
  await assert.rejects(capture(...together(), () => { kept++; }));
  assert.deepEqual([kept, pending().length, there.get("film-0001")!.length], [0, 0, PIECE]);
  cut = [0, 0];
  assert.equal((await capture(...together())).saved, "inbox/0.md");
  assert.equal(there.get("film-0001") === film, true);
});

test("a capture with files taken back brings them along; with one lost it stays and says so", async () => {
  without(true);
  mode = "down";
  await capture(...together());
  const back = await take("eeeeeeee-1", true);
  assert.deepEqual([back!.text, back!.got!.map((f) => f.name), await back!.got![0].text() === film, pending().length], ["look", ["a.mp4", "b.txt"], true, 1]);
  assert.equal(pending()[0].refused, "editing");  // the page may go away while the form has it
  await flush();
  assert.equal(made.size, 0);
  const now = together("eeeeeeee-3");  // changed: a new one, with the same files
  await capture({ ...now[0], text: "look here" }, undefined, now[2]);
  drop("eeeeeeee-1");
  await settled();
  assert.deepEqual([pending().map((x) => x.text), rows()], [["look here"], 4]);
  drop("eeeeeeee-3");
  await settled();
  assert.equal(rows(), 0);
  await capture(...together("eeeeeeee-2"));
  filesDisk()!.clear();
  assert.equal(await take("eeeeeeee-2", true), null);
  assert.equal(pending()[0].refused, "lostHere");
});

test("no room for one piece: they do not wait here half, the form keeps them", async () => {
  without(true);
  mode = "down";
  let left = 1, kept = 0;
  state.beforeWrite = () => { state.noRoom = left-- <= 0; };
  try { await assert.rejects(capture(...together(), () => { kept++; })); }
  finally { state.beforeWrite = null; state.noRoom = false; }
  await settled();
  assert.deepEqual([kept, pending().length, rows()], [0, 0, 0]);
});

test("no room for the files: nothing of them stays behind", async () => {
  without(true);
  state.noRoom = true;
  assert.equal((await capture(...together())).saved, "inbox/0.md");  // sent straight away
  state.noRoom = false;
  await settled();
  assert.deepEqual([pending().length, rows()], [0, 0]);
});
