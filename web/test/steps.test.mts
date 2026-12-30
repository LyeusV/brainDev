// Back on a phone: note, its screen, Overview, out (src/lib/steps.ts), with a small stand-in for window.history.
import { test } from "node:test";
import assert from "node:assert/strict";
import { registerHooks } from "node:module";

registerHooks({ resolve: (name, context, next) => next(name === "./layers" ? "./layers.ts" : name, context) });
const { move, landed, begin, moving } = await import("../src/lib/steps.ts");
const { openLayer, backPressed } = await import("../src/lib/layers.ts");

type Step = { hash: string; state: any };
let steps: Step[] = [], now = 0;
const step = (n: number) => { if (now + n < 0) return; now += n; if (!backPressed()) landed(); };
(globalThis as any).history = {
  get state() { return steps[now].state; },
  pushState: (state: any, _: string, hash?: string) => { steps = [...steps.slice(0, now + 1), { hash: hash ?? steps[now].hash, state }]; now++; },
  replaceState: (state: any, _: string, hash?: string) => { steps[now] = { hash: hash ?? steps[now].hash, state }; },
  go: (n: number) => setTimeout(step, 0, n),
  back: () => setTimeout(step, 0, -1),
};
const settle = () => new Promise((r) => setTimeout(r, 5));
const here = () => steps[now].hash;
const below = () => steps.slice(0, now + 1).map((s) => s.hash);
const open = async (hash: string, phone = true) => { move(hash, here(), phone); await settle(); };
const start = (hash: string, phone = true) => { steps = [{ hash, state: null }]; now = 0; begin(hash, phone); };

test("phone: screen after screen, Back is always Overview", async () => {
  start("#overview");
  for (const p of ["#plans", "#tasks", "#notes", "#plans", "#capture"]) await open(p);
  assert.deepEqual(below(), ["#overview", "#capture"]);
  await open("#overview");
  assert.deepEqual(below(), ["#overview"]);
});

test("phone: a note, a link in it, then its screen or another one", async () => {
  start("#overview");
  await open("#notes"); await open("#notes/a.md"); await open("#notes/b.md");
  assert.deepEqual(below(), ["#overview", "#notes", "#notes/a.md", "#notes/b.md"]);
  history.back(); await settle();
  assert.equal(here(), "#notes/a.md");
  await open("#notes/b.md"); await open("#notes");
  assert.deepEqual(below(), ["#overview", "#notes"]);
  await open("#notes/a.md"); await open("#tasks");
  assert.deepEqual(below(), ["#overview", "#tasks"]);
});

test("phone: an app that starts on its last screen has Overview below; a reload adds nothing", async () => {
  start("#plans");
  assert.deepEqual(below(), ["#overview", "#plans"]);
  begin("#plans", true);
  assert.equal(steps.length, 2);
});

test("phone: the sessions of the agents are one screen, below any is Overview", async () => {
  start("#overview");
  await open("#agent/a");  // a notification
  assert.deepEqual(below(), ["#overview", "#agent/a"]);
  await open("#agent/b");
  assert.deepEqual(below(), ["#overview", "#agent/b"]);
  openLayer(() => {}); openLayer(() => {});  // the list over it, a text in the box
  await open("#agent/c");
  assert.deepEqual(below(), ["#overview", "#agent/c"]);
  await open("#notes"); await open("#notes/a.md"); await open("#agent/a");
  assert.deepEqual(below(), ["#overview", "#agent/a"]);
  await open("#plans"); await open("#agent"); await open("#agent/new");  // the tab, then what it opens
  assert.deepEqual(below(), ["#overview", "#agent/new"]);
  start("#agent/x");
  assert.deepEqual(below(), ["#overview", "#agent/x"]);
  steps = [{ hash: "#overview", state: { pos: 0 } }, { hash: "#agent", state: { pos: 1 } }, { hash: "#agent/x", state: { pos: 2 } }]; now = 2;  // a page of 0.49 loaded anew
  await open("#agent/y");
  assert.deepEqual(below(), ["#overview", "#agent/y"]);
});

test("phone: from a popup and the menu", async () => {
  start("#plans");
  openLayer(() => {});
  await open("#notes");  // the menu, over Plans
  assert.deepEqual(below(), ["#overview", "#notes"]);
  openLayer(() => {});
  await open("#notes/a.md");  // a popup's link takes the popup's step
  assert.deepEqual(below(), ["#overview", "#notes", "#notes/a.md"]);
});

test("phone: two quick changes, and a history shorter than it says", async () => {
  start("#overview");
  await open("#notes"); await open("#notes/a.md");
  move("#tasks", here(), true); move("#tasks/t.md", here(), true);
  await settle();
  assert.deepEqual(below(), ["#overview", "#tasks", "#tasks/t.md"]);
  steps = [{ hash: "#notes/a.md", state: { pos: 9 } }]; now = 0;
  move("#plans", here(), true);
  assert.equal(moving(), true);
  await new Promise((r) => setTimeout(r, 750));
  assert.deepEqual([here(), moving()], ["#plans", false]);
});

test("wide screen: every page is a step, the same one is not", async () => {
  start("#plans", false);
  for (const p of ["#tasks", "#tasks", "#plans", "#notes/a.md"]) await open(p, false);
  assert.deepEqual(below(), ["#plans", "#tasks", "#plans", "#notes/a.md"]);
});
