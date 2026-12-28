import assert from "node:assert/strict";
import { test } from "node:test";
import { keepShared, releaseShared, sharedText, takeShared } from "../src/lib/share.ts";

const boxes = new Map<string, Map<string, Response>>();
(globalThis as any).caches = { has: async (n: string) => boxes.has(n), delete: async (n: string) => boxes.delete(n),
  open: async (n: string) => { const box = boxes.get(n) ?? new Map(); boxes.set(n, box); return { put: async (k: string, r: Response) => { box.set(k, r); }, match: async (k: string) => box.get(k)?.clone(), delete: async (k: string) => box.delete(k) }; } };

test("title, text and address become one text", () => {
  assert.equal(sharedText("A page", "Look: https://a.b/c", "https://a.b/c"), "A page\nLook: https://a.b/c");
  assert.equal(sharedText("A page", "A page https://a.b", ""), "A page https://a.b");
  assert.equal(sharedText("", " ", "https://a.b"), "https://a.b");
});
test("the text is taken once, a file stays until the form lets it go", async () => {
  const form = new FormData();
  form.set("text", "hello"); form.append("files", new File(["abc"], "a.png", { type: "image/png" })); form.append("files", new File([], "empty.txt")); form.append("files", "no file");
  await keepShared(form);
  const got = await takeShared();
  assert.deepEqual([got?.text, got?.files.map((f) => [f.name, f.type, f.size])], ["hello", [["a.png", "image/png", 3]]]);
  assert.deepEqual([got?.left, got?.fresh], [["empty.txt"], true]);
  const more = new FormData();
  more.append("files", new File(["de"], "b.txt"));
  await keepShared(more);  // a second one: the page is loaded anew
  const both = await takeShared();
  assert.deepEqual([both?.text, both?.files.map((f) => f.name), both?.fresh], ["", ["a.png", "b.txt"], true]);
  assert.equal((await takeShared())?.fresh, false);
  await releaseShared([both!.files[1]]);
  const last = await takeShared();
  assert.deepEqual(last?.files.map((f) => f.name), ["b.txt"]);
  await releaseShared([]);
  assert.equal(await takeShared(), null);
  assert.equal(boxes.size, 0);
});
test("too many or too big: their names are told", async () => {
  const form = new FormData();
  for (let n = 0; n < 23; n++) form.append("files", new File(["x"], `${n}.txt`));
  form.append("files", new File([new Uint8Array(20 * 1024 * 1024 + 1)], "big.mp4"));
  await keepShared(form);
  const got = await takeShared();
  assert.deepEqual([got?.files.length, got?.left], [20, ["20.txt", "21.txt", "22.txt", "big.mp4"]]);
  await releaseShared([]);
});
test("an old one is let go, and an empty one is none", async () => {
  const form = new FormData(), now = Date.now;
  form.set("text", "x");
  await keepShared(form);
  Date.now = () => now() + 3_600_000;
  try { assert.equal(await takeShared(), null); } finally { Date.now = now; }
  await keepShared(new FormData());
  assert.equal(await takeShared(), null);
  assert.equal(boxes.size, 0);
});
