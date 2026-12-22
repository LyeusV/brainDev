// The page's address: a file keeps its name whatever is in it, also after a reload.
import { test } from "node:test";
import assert from "node:assert/strict";
import { toHash, readHash } from "../src/lib/hash.ts";

test("any file name comes back as it is", () => {
  for (const arg of ["", "notes/a.md", "notes/50% (a#b).md", "areas/çığ ü?x=1&y+z.md", "notes/it's 100%25.md", "a//b"]) {
    const hash = toHash("notes", arg);
    assert.deepEqual(readHash(hash), { panel: "notes", arg });
    assert.deepEqual(readHash(new URL(hash, "http://127.0.0.1/").hash), { panel: "notes", arg });  // as the browser gives it
  }
});

test("addresses written by hand or kept by an older version", () => {
  assert.deepEqual(readHash("#notes/50% x.md"), { panel: "notes", arg: "50% x.md" });
  assert.deepEqual(readHash("#files/a b/ç.md"), { panel: "files", arg: "a b/ç.md" });
  assert.deepEqual(readHash(""), { panel: "overview", arg: "" });
});
