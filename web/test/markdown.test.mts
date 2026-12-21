// node --test test/  (Node 22.6+: runs TypeScript directly). The n-th drawn task box must map to the n-th task line.
import { test } from "node:test";
import assert from "node:assert/strict";
import { taskLines, flipTask, prepare } from "../src/lib/mdTasks.ts";

test("three tasks in a row", () => {
  assert.deepEqual(taskLines("# t\n\n- [ ] a\n- [ ] b\n- [ ] c\n"), [2, 3, 4]);
});

test("same text twice, nested, numbered, after code and frontmatter", () => {
  const text = "---\ntitle: x\n---\n# t\n\n```\n- [ ] in code\n```\n\n    - [ ] indented code\n\n- [ ] same\n- [ ] same\n  - [x] child\n1. [ ] one\n\n- [ ]\n- plain\n";
  const lines = text.split("\n");
  const got = taskLines(text);
  assert.deepEqual(got.map((n) => lines[n]), ["- [ ] same", "- [ ] same", "  - [x] child", "1. [ ] one"]);
  assert.deepEqual(got, [11, 12, 13, 14]);
});

test("flip", () => {
  assert.equal(flipTask("- [ ] a"), "- [x] a");
  assert.equal(flipTask("  * [X] b"), "  * [ ] b");
  assert.equal(flipTask("plain"), "plain");
});

test("wiki links inside code stay as written", () => {
  const out = prepare("a [[x]] `[[y]]` b\n```\n[[z]]\n```\n[[w|W]]");
  assert.ok(out.includes('data-wiki="x"'));
  assert.ok(out.includes("`[[y]]`"));
  assert.ok(out.includes("\n[[z]]\n"));
  assert.ok(out.includes('data-wiki="w">W</a>'));
});
