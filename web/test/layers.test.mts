// Back closes popups instead of leaving the page (src/lib/layers.ts), with a small stand-in for window.history.
import test from "node:test";
import assert from "node:assert/strict";
import { openLayer, backPressed, leaveLayers } from "../src/lib/layers.ts";

let steps: string[] = ["page"];
let changes = 0;  // popstates that reached the page
const back = () => { steps.pop(); if (!backPressed()) changes++; };
(globalThis as any).history = { pushState: () => steps.push("layer"), back: () => queueMicrotask(back) };
const settle = () => new Promise((r) => setTimeout(r, 0));
const reset = () => { steps = ["page"]; changes = 0; };

test("Back closes the popup and stays on the page", async () => {
  reset();
  let open = true;
  const release = openLayer(() => { open = false; });
  back(); await settle();
  release();  // the component is gone: its step was used already
  await settle();
  assert.deepEqual([open, steps.length, changes], [false, 1, 0]);
});

test("closing with the button takes its history step back", async () => {
  reset();
  openLayer(() => assert.fail("not asked"))();
  await settle();
  assert.deepEqual([steps.length, changes], [1, 0]);
  back(); await settle();
  assert.equal(changes, 1);  // the next Back is a real one
});

test("closed and opened again at once: the step stays, the next close does not leave the page", async () => {
  reset();
  // As in Chrome: Back goes to the step it was asked from, also when another one was added meanwhile.
  const plain = history.back;
  (history as any).back = () => { const to = steps.length - 1; setTimeout(() => { steps.length = Math.min(steps.length, to); if (!backPressed()) changes++; }, 2); };
  const wait = () => new Promise((r) => setTimeout(r, 80));
  let close = openLayer(() => {});
  close(); close = openLayer(() => {});  // the keyboard corrects the first word
  await wait();
  assert.deepEqual([steps.length, changes], [2, 0]);
  close(); await wait();
  assert.deepEqual([steps.length, changes], [1, 0]);
  openLayer(() => {})(); openLayer(() => {})(); await wait();  // opened and closed before the first Back came
  assert.deepEqual([steps.length, changes], [1, 0]);
  const low = openLayer(() => {}), top = openLayer(() => {});
  top(); low(); await wait();
  assert.deepEqual([steps.length, changes], [1, 0]);
  (history as any).back = plain;
});

test("a refused close (unsaved text) keeps the popup and its step", async () => {
  reset();
  let answer: unknown = Promise.resolve(false);
  openLayer(() => answer);
  back(); await settle();
  assert.equal(steps.length, 2);
  answer = undefined;
  back(); await settle();
  assert.deepEqual([steps.length, changes], [1, 0]);
});

test("two popups close one by one; a page change drops them", async () => {
  reset();
  const closed: string[] = [];
  openLayer(() => closed.push("low"));
  openLayer(() => closed.push("top"));
  back(); await settle();
  assert.deepEqual(closed, ["top"]);
  assert.equal(leaveLayers(), true);
  assert.equal(leaveLayers(), false);
  back(); await settle();
  assert.deepEqual([closed.length, changes], [1, 1]);
});
