// Which drawer a swipe moves (src/lib/swipe.ts): the sessions first, the main menu over them, never both.
import test from "node:test";
import assert from "node:assert/strict";
import { drawerFor, type Drawer } from "../src/lib/swipe.ts";

const drawer = (open = false, usable = true) => {
  const d = { is: open, open: () => d.is, usable: () => usable, pull: () => {}, done: (now: boolean) => { d.is = now; }, width: () => 260 };
  return d;
};
const go = (right: boolean, menu: Drawer, own: Drawer | null) => { const d = drawerFor(right, menu, own); d?.done(right); return d; };

test("in a session: sessions, then the menu, and back in the other order", () => {
  const menu = drawer(), own = drawer();
  assert.deepEqual([go(true, menu, own), go(true, menu, own), go(true, menu, own)], [own, menu, null]);
  assert.deepEqual([go(false, menu, own), go(false, menu, own), go(false, menu, own)], [menu, own, null]);
});

test("elsewhere, and where the sessions fill the screen: the menu at once", () => {
  for (const own of [null, drawer(false, false), drawer(true, false)]) {
    const menu = drawer();
    assert.equal(go(true, menu, own), menu);
    assert.equal(go(false, menu, own), menu);
    assert.equal(go(false, menu, own), null);
  }
});

test("the menu opened with its button: no swipe opens the sessions under it", () => {
  const menu = drawer(true), own = drawer();
  assert.equal(go(true, menu, own), null);
  assert.equal(own.is, false);
});

test("a wide screen has no drawers", () => {
  assert.equal(go(true, drawer(false, false), drawer(false, false)), null);
});

test("a floating menu does not come from the side: the sessions still do", () => {
  const menu = drawer(false, false), own = drawer();
  assert.deepEqual([go(true, menu, own), go(true, menu, own), go(false, menu, own), go(false, menu, own), go(true, menu, null)], [own, null, own, null, null]);
});
