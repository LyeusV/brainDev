// Which way a swipe moves the open screen's drawer (src/lib/swipe.ts).
import test from "node:test";
import assert from "node:assert/strict";
import { drawerFor, type Drawer } from "../src/lib/swipe.ts";

const drawer = (open = false, usable = true) => {
  const d = { is: open, open: () => d.is, usable: () => usable, pull: () => {}, done: (now: boolean) => { d.is = now; }, width: () => 260 };
  return d;
};
const go = (right: boolean, own: Drawer | null) => { const d = drawerFor(right, own); d?.done(right); return d; };

test("the sessions come with a swipe to the right and go with one to the left", () => {
  const own = drawer();
  assert.deepEqual([go(true, own), go(true, own), go(false, own), go(false, own)], [own, null, own, null]);
});

test("a screen without a drawer, or a wide one: a swipe moves nothing", () => {
  for (const own of [null, drawer(false, false), drawer(true, false)]) assert.deepEqual([go(true, own), go(false, own)], [null, null]);
});
