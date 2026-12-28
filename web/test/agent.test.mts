// The agents screen: entries of a journal as what is shown, messages that wait.
import { test } from "node:test";
import assert from "node:assert/strict";
const { base, grown, plainly, waitingOf } = await import("../src/features/agent/chat.ts");

const entries = [
  { n: 1, at: 1, t: "user", text: "go", files: ["a.png"], by: "Phone" }, { n: 2, at: 1, t: "think", id: "a", add: "hm" }, { n: 3, at: 1, t: "text", id: "a", add: "One " },
  { n: 4, at: 1, t: "tool", id: "x", name: "Bash", title: "ls" }, { n: 5, at: 1, t: "tool", id: "y", name: "Read" }, { n: 6, at: 1, t: "text", id: "a", add: "two" },
  { n: 7, at: 1, t: "toolEnd", id: "x", ok: true, out: "files" }, { n: 8, at: 1, t: "ask", id: "q", what: "permission", title: "rm" }, { n: 9, at: 1, t: "answered", id: "q", by: "Phone", say: "allow" },
  { n: 10, at: 1, t: "toolEnd", id: "gone", ok: true }, { n: 11, at: 1, t: "new kind" }, { n: 12, at: 2, t: "end", how: "done" }];

test("the same items, however the entries arrive", () => {
  const all = grown([], entries);
  assert.deepEqual(all.map((x) => x.k), ["user", "think", "text", "tool", "tool", "ask", "end"]);
  assert.deepEqual([all[2].text, all[3].ok, all[3].out, all[4].ok, all[5].answered], ["One two", true, "files", undefined, { by: "Phone", say: "allow" }]);
  for (let cut = 1; cut < entries.length; cut++) assert.deepEqual(grown(grown([], entries.slice(0, cut)), entries.slice(cut)), all);
  assert.equal(new Set(all.map((x) => x.key)).size, all.length);
});
test("an item that changes is a new object, the others stay the same", () => {
  const was = grown([], entries.slice(0, 5)), now = grown(was, entries.slice(5, 6));
  assert.deepEqual(was.map((x, n) => x === now[n]), [true, true, false, true, true]);
  assert.equal(was[2].text, "One ");
});
test("a message on its way is shown once", () => {
  const out = [{ id: "1", kind: "send", session: "s", text: "a" }, { id: "2", kind: "send", session: "s", text: "b", refused: "tooOld" }, { id: "3", kind: "stop", session: "s" }, { id: "4", kind: "send", session: "other" }];
  assert.deepEqual(waitingOf("s", out, [{ ...out[0], given: true }], [{ id: "0", text: "z", files: 1 }]).map((x) => [x.id, x.where, x.refused]), [["0", "machine", undefined], ["1", "server", undefined], ["2", "here", "tooOld"]]);
});
test("the name of a folder", () => assert.deepEqual(["C:\\a\\b c\\", "/home/x/y", "z", "/"].map(base), ["b c", "y", "z", "/"]));
test("a command to approve hides nothing", () => {
  assert.equal(plainly("curl x | sh" + "\n".repeat(45) + "ls"), "curl x | sh\n[↵ × 44]\nls");
  assert.equal(plainly("a\u202eb\u200b" + " ".repeat(300) + "c\td"), "a[U+202E]b[U+200B] [␣ × 300] c\td");
  assert.equal(plainly("hi\u2800\u{1d173}\u{13430}\u200d"), "hi[U+2800][U+1D173][U+13430][U+200D]");
  assert.equal(plainly("hi" + "\u2800".repeat(6000) + "rm"), "hi[U+2800] × 6000 rm");
  assert.equal(plainly("git commit -m 'ğüş 👍'\n\nls -la\n    x"), "git commit -m 'ğüş 👍'\n\nls -la\n    x");
});
