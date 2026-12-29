// What waits to be sent, shown as if it were done.
import { test } from "node:test";
import assert from "node:assert/strict";
import "./fakeBrowser.mts";

const { overlay } = await import("../src/lib/overlay.ts");
const { waitingPath } = await import("../src/lib/queue.ts");
let n = 0;
const act = (panel: string, action: string, body: any, more: any = {}): any => ({ id: `op-000${++n}`, kind: "act", panel, action, body, text: "x", note: "", target: "", at: "2026-12-27T10:00:00Z", ...more });
const item = (line: number, text: string, done = false, notes = "") => ({ line, text, done, notes });
const plans = () => ({ today: "2026-12-27", older: [{ day: "2026-11-01", path: "o", items: [item(3, "ancient")] }], openCount: 4, projects: [],
  days: [{ day: "2026-12-27", path: "p", items: [item(3, "milk"), item(4, "bread", true), item(5, "milk")], today: true, later: false, open: 2 },
    { day: "2026-12-26", path: "q", items: [item(3, "late")], today: false, later: false, open: 1 }] });
const rows = (d: any, day: string) => d.days.find((x: any) => x.day === day)?.items.map((i: any) => `${i.done ? "x" : " "} ${i.text}${i.notes ? ": " + i.notes : ""}`);

test("plan items: added, ticked, changed, moved and deleted, each on the one before it", () => {
  const add = act("plans", "add", { day: "2026-12-29", text: "new" }), tick = act("plans", "setDone", { of: add.id, day: "2026-12-29", line: -1, text: "new", done: true });
  const move = act("plans", "editItem", { of: tick.id, day: "2026-12-29", line: -1, text: "new", newText: "newer", notes: "n", newDay: "2026-12-27" });
  const given = plans(), was = JSON.stringify(given);
  const d = overlay("plans", given, [add, tick, move, act("plans", "deleteItem", { day: "2026-12-27", line: 5, text: "milk" }), act("plans", "editItem", { day: "2026-11-01", line: 3, text: "ancient", newDay: "2026-12-27" })]);
  assert.deepEqual(rows(d, "2026-12-27"), ["  milk", "x bread", "x newer: n", "  ancient"]);
  assert.deepEqual([rows(d, "2026-12-29"), d.older.length, d.openCount], [[], 0, 3]);
  assert.equal(d.days[0].items[2].op, move.id);
  assert.equal(d.days[0].items[2].waits, true);
  assert.equal(JSON.stringify(given), was);  // what the server gave is not touched
});

test("one the server has already done, or that has no place any more, changes nothing", () => {
  const d = overlay("plans", plans(), [act("plans", "deleteItem", { day: "2026-12-26", line: 3, text: "gone" }), act("plans", "setDone", { day: "2026-12-27", line: 9, text: "milk", done: true })]);
  assert.deepEqual(rows(d, "2026-12-27"), ["  milk", "x bread", "  milk"]);  // two of them: it is not known which
  assert.deepEqual(rows(overlay("plans", plans(), [act("plans", "moveOpen", { day: "2026-12-27", newDay: "2026-12-28" })]), "2026-12-28"), ["  milk", "  milk"]);
});

test("tasks: a new one, a promoted item, changes, a delete", () => {
  const given = { today: "2026-12-27", statuses: [], projects: [], openCount: 1, tasks: [{ path: "tasks/a.md", title: "a", status: "active", due: "", hash: "h1", description: "", late: "" }] };
  const add = act("tasks", "addTask", { title: "b" }, { text: "b" }), path = waitingPath("tasks", add.id);
  const d = overlay("tasks", given, [add, act("tasks", "editTask", { path, hash: "", due: "2026-12-20", notes: "n" }), act("plans", "promote", { title: "c", status: "open" }), act("tasks", "moveTask", { path: "tasks/a.md", hash: "h1", status: "done" })]);
  assert.deepEqual(d.tasks.map((t: any) => [t.title, t.status, t.due, t.late, t.description]), [["a", "done", "", "", ""], ["b", "inbox", "2026-12-20", "late", "n"], ["c", "inbox", "", "", ""]]);
  assert.equal(d.openCount, 2);
  assert.deepEqual(overlay("tasks", given, [act("notes", "trash", { path: "tasks/a.md" })]).tasks, []);
});

test("notes, files and trash", () => {
  const note: any = { id: "note-00001", kind: "note", text: "# Title\n\nbody", note: "", target: "private", at: "2026-12-27T10:00:00Z" };
  const d = overlay("notes", { folders: [], notes: [{ path: "notes/a.md" }, { path: "notes/b.md" }] }, [note, act("files", "trash", { path: "notes/a.md" })]);
  assert.deepEqual(d.notes.map((x: any) => [x.path, x.title, x.preview, x.private, x.waits]), [["notes/b.md", undefined, undefined, undefined, undefined], ["private/~note-00001.md", "Title", "body", true, true]]);
  assert.deepEqual(overlay("trash", { items: [{ id: "1" }, { id: "2" }], count: 2 }, [act("trash", "restore", { id: "1" })]).items, [{ id: "2" }]);
});

test("a note that is pinned here is on top at once", () => {
  const note = (path: string) => ({ path }), d = { folders: [], notes: [note("a.md"), note("b.md")], pinned: ["a.md"] };
  assert.deepEqual(overlay("notes", d, [act("notes", "pin", { path: "b.md", on: true })]).pinned, ["b.md", "a.md"]);
  assert.deepEqual(overlay("notes", d, [act("notes", "pin", { path: "a.md", on: false }), act("notes", "pin", { path: "b.md", on: true })]).pinned, ["b.md"]);
  assert.deepEqual(overlay("notes", { folders: [], notes: [] }, [act("notes", "pin", { path: "b.md", on: true })]).pinned, ["b.md"]);
});

test("a delete the server refused: the thing is shown again, as it is there", () => {
  const no = { refused: "changedMeanwhile" };
  assert.deepEqual(rows(overlay("plans", plans(), [act("plans", "deleteItem", { day: "2026-12-27", line: 4, text: "bread" }, no), act("plans", "moveOpen", { day: "2026-12-26", newDay: "2026-12-27" }, no)]), "2026-12-27"), ["  milk", "x bread", "  milk"]);
  const data = { today: "2026-12-27", tasks: [{ path: "tasks/a.md", title: "a", status: "inbox" }] };
  assert.equal(overlay("tasks", data, [act("tasks", "trashTask", { path: "tasks/a.md" }, no)]).tasks.length, 1);
  assert.equal(overlay("tasks", data, [act("tasks", "trashTask", { path: "tasks/a.md" })]).tasks.length, 0);
});

test("what comes again: added, changed, left out on a day and deleted before it is sent; the changes of one keep together", () => {
  const act = (id: string, action: string, body: any) => ({ id, kind: "act", panel: "plans", action, body, text: "x", at: "2026-12-29T09:00:00Z" }) as any;
  const add = act("1", "addRepeat", { key: "ra", text: "Rent", every: "monthly", day: "2026-12-31", remind: 7 });
  const edit = act("2", "editRepeat", { key: "ra", text: "House rent", every: "monthly", day: "2026-12-31", remind: null });
  const skip = act("3", "skipRepeat", { key: "ra", day: "2027-01-31" });
  const given = { today: "2026-12-29", days: [], older: [], repeats: [] };
  const [r] = overlay("plans", given, [add, edit, skip]).repeats;
  assert.deepEqual([r.text, r.remind, r.skip, r.checked, r.waits], ["House rent", null, ["2027-01-31"], "2026-12-28", true]);
  assert.deepEqual(overlay("plans", given, [add, edit, skip, act("4", "skipRepeat", { key: "ra", day: "2027-01-31", on: false })]).repeats[0].skip, []);
  assert.equal(overlay("plans", given, [add, edit, act("4", "deleteRepeat", { key: "ra" })]).repeats.length, 0);
  const known = { ...given, repeats: [{ ...r, waits: false }] };
  assert.equal(overlay("plans", known, [{ ...act("4", "deleteRepeat", { key: "ra" }), refused: "changedMeanwhile" }]).repeats.length, 1);  // refused: it is still there
});
