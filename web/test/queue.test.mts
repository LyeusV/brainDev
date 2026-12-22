// The way of a typed text to the server: it leaves this browser only when it has arrived, and arrives once.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

registerHooks({ resolve: (name, context, next) => next(/^\.\.?\//.test(name) && !/\.m?[jt]s$/.test(name) ? name + ".ts" : name, context) });

const store = new Map<string, string>();
let full = false;
(globalThis as any).localStorage = {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => { if (full) throw new Error("QuotaExceededError"); store.set(k, String(v)); },
  removeItem: (k: string) => { store.delete(k); },
  key: (i: number) => [...store.keys()][i] ?? null,
  get length() { return store.size; },
};

// A small server: answers as told, does a create or capture once per id, checks the hash of a save.
type Call = { path: string; body: any };
let calls: Call[], mode: "ok" | "down" | "lost" | number, made: Map<string, any>, notes: Map<string, string>;
(globalThis as any).fetch = async (path: string, init: any) => {
  if (mode === "down") throw new TypeError("no network");
  const body = init?.body ? JSON.parse(init.body) : null;
  calls.push({ path, body });
  const answer = (status: number, data: any) => {
    if (mode === "lost") throw new TypeError("the answer was lost");
    return new Response(JSON.stringify(data), { status });
  };
  if (path === "/api/status") return answer(200, { csrf: "new" });
  if (typeof mode === "number") return answer(mode, { error: mode === 400 ? "tooLong" : mode === 403 ? "badCsrf" : "serverError" });
  if (path === "/api/capture/add") {
    if (!made.has(body.id)) made.set(body.id, `inbox/${made.size}.md`);
    return answer(200, { saved: made.get(body.id) });
  }
  if (path === "/api/notes/create") {
    if (!made.has(body.id)) { made.set(body.id, `notes/${made.size}.md`); notes.set(made.get(body.id), body.text); }
    const p = made.get(body.id);
    return answer(200, { path: p, text: notes.get(p), hash: "h:" + notes.get(p) });
  }
  if (body.hash !== "h:" + notes.get(body.path)) return answer(409, { error: "changedMeanwhile" });
  notes.set(body.path, body.text);
  return answer(200, { path: body.path, text: body.text, hash: "h:" + body.text });
};

const { capture, flush, pending } = await import("../src/lib/queue.ts");
const drafts = await import("../src/lib/drafts.ts");
const { resend, onScreen, openNow } = await import("../src/lib/resend.ts");
const item = (text: string) => ({ kind: "capture" as const, text, note: "", target: "inbox" });

beforeEach(() => { store.clear(); full = false; calls = []; mode = "ok"; made = new Map(); notes = new Map(); });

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
  for (const status of [401, 403, 429, 500, 502]) {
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

test("two flushes at once send each text once", async () => {
  mode = "down";
  for (const x of ["a", "b", "c"]) await capture(item(x));
  mode = "ok";
  await Promise.all([flush(), flush(), flush()]);
  assert.deepEqual(calls.map((c) => c.body.text), ["a", "b", "c"]);
});

test("no room in the browser: the caller hears it", async () => {
  mode = "down"; full = true;
  await assert.rejects(capture(item("x")));
});

test("the waiting list of an older version is still sent", async () => {
  store.set("brainWeb.captureQueue", JSON.stringify([{ text: "old", note: "", target: "private", at: "2026-12-20T10:00:00.000Z" }]));
  assert.equal(await flush(), 1);
  assert.equal(calls[0].body.text, "old");
  assert.match(calls[0].body.id, /^[0-9A-Za-z-]{8,64}$/);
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

test("a text open in another tab is left to that tab", async () => {
  onScreen("notes:notes/c.md", false);
  drafts.forget("notes:notes/c.md");
  const held: { name: string }[] = [];
  const was = Object.getOwnPropertyDescriptor(globalThis, "navigator");
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { locks: {
    query: async () => ({ held }),
    request: async (name: string, a: any, b?: any) => { held.push({ name }); await (b ?? a)(); held.splice(held.findIndex((x) => x.name === name), 1); },
  } } });
  try {
    notes.set("notes/t.md", "old");
    drafts.keep("notes:notes/t.md", { text: "mine", hash: "h:old" });
    held.push({ name: "brainWeb.open.notes:notes/t.md" });
    assert.equal(await resend(), 0);
    held.length = 0;
    onScreen("quick:1", true);
    assert.deepEqual([...await openNow()], ["quick:1"]);
    assert.equal(held.length, 1);
    onScreen("quick:1", false);
    await new Promise((r) => setTimeout(r));
    assert.equal(held.length, 0);
    assert.equal(await resend(), 1);
  } finally { Object.defineProperty(globalThis, "navigator", was!); }
});

test("a kept text goes on, asks, or is done", () => {
  const d = { text: "mine", hash: "1", at: 0 };
  assert.equal(drafts.compare(null, "x", "1"), "none");
  assert.equal(drafts.compare(d, "mine", "2"), "none");
  assert.equal(drafts.compare(d, "old", "1"), "goOn");
  assert.equal(drafts.compare(d, "newer", "2"), "ask");
});
