import assert from "node:assert/strict";
import { test } from "node:test";
import { keepShared, sharedText, takeShared } from "../src/lib/share.ts";

const boxes = new Map<string, Map<string, Response>>();
(globalThis as any).caches = { has: async (n: string) => boxes.has(n), delete: async (n: string) => boxes.delete(n),
  open: async (n: string) => { const box = boxes.get(n) ?? new Map(); boxes.set(n, box); return { put: async (k: string, r: Response) => { box.set(k, r); }, match: async (k: string) => box.get(k)?.clone() }; } };

test("title, text and address become one text", () => {
  assert.equal(sharedText("A page", "Look: https://a.b/c", "https://a.b/c"), "A page\nLook: https://a.b/c");
  assert.equal(sharedText("A page", "A page https://a.b", ""), "A page https://a.b");
  assert.equal(sharedText("", " ", "https://a.b"), "https://a.b");
});
test("what was shared is taken once", async () => {
  const form = new FormData();
  form.set("text", "hello"); form.append("files", new File(["abc"], "a.png", { type: "image/png" })); form.append("files", new File([], "empty.txt")); form.append("files", "no file");
  await keepShared(form);
  const got = await takeShared();
  assert.deepEqual([got?.text, got?.files.map((f) => [f.name, f.type, f.size])], ["hello", [["a.png", "image/png", 3]]]);
  assert.equal(await takeShared(), null);
  assert.equal(boxes.size, 0);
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
