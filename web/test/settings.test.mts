// What this device remembers (src/lib/settings.svelte.ts).
import { test } from "node:test";
import assert from "node:assert/strict";
import { local } from "./fakeBrowser.mts";

const g = globalThis as any;
g.$state = (x: any) => x;
g.window ??= Object.assign(new EventTarget(), { matchMedia: () => new EventTarget() });

test("the switch of the floating menu's trial is gone, the other choices stay", async () => {
  local.set("brainWeb.menuFloats", "0");
  local.set("brainWeb.theme", "dark");
  const { settings } = await import("../src/lib/settings.svelte.ts");
  assert.equal(local.has("brainWeb.menuFloats"), false);
  assert.equal(settings.theme, "dark");
});
