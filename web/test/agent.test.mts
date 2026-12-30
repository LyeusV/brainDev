// The agents screen: entries of a journal as what is shown, messages that wait.
import { test } from "node:test";
import { works } from "../src/features/agent/sessions.ts";
import assert from "node:assert/strict";
const { base, brief, changedIn, counted, folded, grown, nowhere, opens, plainly, sizeOf, waitingOf } = await import("../src/features/agent/chat.ts");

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
test("steps that follow each other are one line", () => {
  const tool = (n: number, name: string) => ({ n, at: 1, t: "tool", id: String(n), name }), say = (n: number) => ({ n, at: 1, t: "text", id: "m" + n, add: "x" });
  const all = grown([], [say(1), tool(2, "Read"), { n: 3, at: 1, t: "think", id: "t", add: "hm" }, tool(4, "Bash"), tool(5, "Read"), say(6), tool(7, "Odd"), { n: 8, at: 1, t: "quiet", seconds: 60 }]);
  const now = folded(all) as any[];
  assert.deepEqual(now.map((x) => [x.k, x.key]), [["text", "1"], ["steps", "2"], ["text", "6"], ["tool", "7"], ["quiet", "8"]]);
  assert.deepEqual(counted(now[1].items), [["read", 2], ["run", 1]]);
  assert.deepEqual(counted([all[6]]), [["other", 1]]);
  assert.deepEqual(folded(grown(all, [say(9)])).map((x) => x.k), ["text", "steps", "text", "tool", "text"]);  // it was heard again
  assert.deepEqual(["C:\\a\\b.md", "/x/y.ts", "ls -la /x", "/bin/x -a", "words"].map(brief), ["b.md", "y.ts", "ls -la /x", "/bin/x -a", "words"]);
});
test("what was said in a terminal and found later stands where it belongs", () => {
  const user = (n: number, more = {}) => ({ n, at: n, t: "user", text: "u" + n, ...more }), say = (n: number, more = {}) => ({ n, at: n, t: "text", id: "m" + n, add: "t" + n, ...more });
  const list = [user(1), say(2), { n: 3, at: 3, t: "end", how: "done" }, user(4), say(5), user(6, { place: 3 }), say(7, { place: 3 }), { ...say(8), id: "m7", add: "+" }, user(9, { place: 0 }), user(10)];
  const all = grown([], list);
  assert.deepEqual(all.map((x) => x.key), ["9", "1", "2", "3", "6", "7", "4", "5", "10"]);
  assert.equal(all[5].text, "t7+");
  for (let cut = 1; cut < list.length; cut++) assert.deepEqual(grown(grown([], list.slice(0, cut)), list.slice(cut)), all);
});
test("a message the agent did not get while it worked waits again", () => {
  const all = grown([], [{ n: 1, at: 1, t: "user", text: "go", order: "a" }, { n: 2, at: 1, t: "user", text: "now", order: "b", now: true }]);
  assert.deepEqual(grown(all, [{ n: 3, at: 1, t: "back", order: "b" }]).map((x) => x.order), ["a"]);
});
test("pieces the server put together keep the key of the first", () => assert.deepEqual(grown([], [{ n: 9, from: 3, at: 1, t: "text", id: "a", add: "x" }]).map((x) => x.key), ["3"]));
test("the name of a folder", () => assert.deepEqual(["C:\\a\\b c\\", "/home/x/y", "z", "/"].map(base), ["b c", "y", "z", "/"]));
test("a command to approve hides nothing", () => {
  assert.equal(plainly("curl x | sh" + "\n".repeat(45) + "ls"), "curl x | sh\n[↵ × 44]\nls");
  assert.equal(plainly("a\u202eb\u200b" + " ".repeat(300) + "c\td"), "a[U+202E]b[U+200B] [␣ × 300] c\td");
  assert.equal(plainly("hi\u2800\u{1d173}\u{13430}\u200d"), "hi[U+2800][U+1D173][U+13430][U+200D]");
  assert.equal(plainly("hi" + "\u2800".repeat(6000) + "rm"), "hi[U+2800] × 6000 rm");
  assert.equal(plainly("git commit -m 'ğüş 👍'\n\nls -la\n    x"), "git commit -m 'ğüş 👍'\n\nls -la\n    x");
});

const { busy, byProject, found, isNew, opensWith } = await import("../src/features/agent/sessions.ts");
test("the list of sessions: by project, the one used last and the newest session on top", () => {
  const row = (id: string, state: string, at: number, cwd = "") => ({ id, state, at, made: 0, title: id, agent: "claude", cwd });
  const groups = (rows: any[]) => byProject(rows, (s: any) => s.on ?? "pc").map((g: any) => [g.name, g.rows.map((x: any) => x.id).join("")]);
  assert.deepEqual(groups([row("a", "idle", 5, "C:\\code\\shop"), row("b", "idle", 9, "C:/brain/"), row("c", "asks", 7, "c:/Code/Shop"), { ...row("d", "idle", 8, "/home/u/shop"), on: "laptop" }, row("e", "idle", 1)]),
    [["brain", "b"], ["shop", "dca"], ["", "e"]]);
  assert.deepEqual(groups([row("a", "idle", 5, "C:/x/web"), row("b", "idle", 4, "C:/y/web"), row("c", "idle", 3, "C:/y"), { ...row("d", "idle", 2, "/srv/y/web"), on: "laptop" }]), [["x/web", "a"], ["y/web", "bd"], ["y", "c"]]);
  const all = [row("a", "idle", 5), row("b", "running", 9), row("c", "idle", 12), row("d", "asks", 1), row("e", "failed", 11)];
  assert.deepEqual(all.filter(busy).map((x) => x.id), ["b", "d"]);
  assert.deepEqual(all.map((x) => isNew(x, { a: 5, c: 11 }, 10)), [false, false, true, false, true]);
  assert.deepEqual([found("dün GOAL", "Dünkü goal durumu"), found("goal x", "goal")], [true, false]);
});
test("what a session works with", () => {
  const agent = { models: [{ id: "opus", name: "Opus 5.6" }] };
  assert.equal(works({ model: "opus", effort: "high" }, agent), "Opus 5.6 · high");
  assert.equal(works({ model: "opus", effort: "", real: "Opus 5.5", realEffort: "medium" }, agent), "Opus 5.5 · medium");
  assert.equal(works({ model: "", effort: "" }, undefined), "");
});
test("changed files: a turn's list in parts, each file once over the turns", () => {
  const f = (path: string, more = {}) => ({ path, how: "", plus: 1, minus: 0, diff: "@@\n+x", ...more });
  const items = grown([], [{ n: 1, at: 1, t: "changed", id: "t1", files: [f("a"), f("b", { how: "new" })] }, { n: 2, at: 1, t: "changed", id: "t1", files: [f("tmp", { how: "new" })] }, { n: 3, at: 2, t: "end", how: "done" },
    { n: 4, at: 3, t: "changed", id: "t2", files: [f("c", { was: "b", minus: 2 }), f("tmp", { how: "gone", plus: 0 }), f("pic", { plus: null, minus: null, diff: "" })] }]);
  assert.deepEqual(items.map((x) => x.changed?.length), [3, undefined, 3]);
  assert.deepEqual(changedIn(items).map((x) => [x.path, x.how, x.plus, x.minus, x.turns.length]), [["pic", "", 0, 0, 1], ["c", "new", 2, 2, 2], ["a", "", 1, 0, 1]]);
});

test("a file for the chat: told twice it is there once", () => {
  const e = { n: 4, at: 9, t: "file", id: "g", name: "Rapor.pdf", sha: "ab", size: 1_250_000 };
  const items = grown(grown([], [e]), [{ ...e, n: 5 }, { ...e, n: 6, id: "h", name: "b.zip", error: "diskFull" }]);
  assert.deepEqual(items.map((x) => [x.key, x.k, x.name, x.error]), [["4", "file", "Rapor.pdf", undefined], ["6", "file", "b.zip", "diskFull"]]);
  assert.deepEqual(["a.PNG", "b.pdf", "c.svg", "pdf"].map(opens), ["picture", "pdf", "", ""]);
  assert.deepEqual([8, 1500, 1_250_000].map(sizeOf), ["8 B", "2 KB", "1.3 MB"]);
});

test("a message that waits until the limit begins anew says so", () => {
  const w = waitingOf("s", [], [], [{ id: "a", text: "Go on", from: 1798507080, auto: true }, { id: "b", text: "x" }]);
  assert.deepEqual(w.map((x: any) => [x.id, x.from, x.auto]), [["a", 1798507080, true], ["b", undefined, undefined]]);
  assert.equal(grown([], [{ n: 1, at: 1, t: "user", text: "Go on", auto: true, order: "a" }])[0].auto, true);
});

test("a link in the agent's words to a file of that computer goes nowhere, a given file can be saved and opened", () => {
  const link = (href: string, md: boolean) => { const a: any = { getAttribute: () => href, closest: (s: string) => (s === "a" || (s === ".md" && md) ? a : null) }; return a as Element; };
  assert.deepEqual([link("C:/x/report.docx", true), link("/api/agent/file?sha=1", true), link("https://example.com", true)].map(nowhere), [true, true, false]);
  assert.deepEqual([link("/api/agent/file?sha=1&save=report.docx", false), link("/api/agent/file?sha=1", false)].map(nowhere), [false, false]);
  assert.equal(nowhere({ closest: () => null } as unknown as Element), false);
});

test("phone: the tab opens what was open last, a new session when there is none", () => {
  const there = (id: string) => id === "a";
  assert.deepEqual([opensWith(null, true, there), opensWith("new", true, there), opensWith("a", true, there), opensWith("gone", true, there)], ["new", "new", "a", "new"]);
  assert.equal(opensWith("gone", false, there), "gone");  // the server has not answered yet
});
test("steps that came later than what was said around them: right behind it, also where that itself was found later", () => {
  const items = grown([], [{ n: 1, at: 1, t: "user", text: "a" }, { n: 2, at: 1, t: "end", how: "done" }, { n: 3, at: 9, t: "user", text: "b" }, { n: 4, at: 5, t: "user", text: "there", there: true, place: 2 }, { n: 5, at: 5, t: "text", id: "there1", add: "yes", place: 2 },
    { n: 6, at: 5, t: "tool", id: "t1", title: "ls", behind: 4 }, { n: 7, at: 5, t: "toolEnd", id: "t1", ok: true, out: "x", behind: 4 }, { n: 8, at: 5, t: "tool", id: "t2", title: "pwd", behind: 4 }, { n: 9, at: 5, t: "tool", id: "t3", title: "rm", behind: 5 },
    { n: 10, at: 5, t: "text", id: "there2", add: "late", place: 2 }] as any);
  assert.deepEqual(items.map((x) => x.text ?? x.title ?? x.k), ["a", "end", "there", "ls", "pwd", "yes", "rm", "late", "b"]);
  assert.equal(items[3].ok, true);
});
