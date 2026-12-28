// The panel's notes (src/features/panel/text.ts) are read and changed as the server does it (runtime/panel/text.py): the same cases.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { apply, currentRow, daysOf, headingFor, lateBy, listLine, overlay, parse, rowsOn, shift, tableLine, weekdayOf } from "../src/features/panel/text.ts";

const cases = JSON.parse(readFileSync(new URL("panelCases.json", import.meta.url), "utf8"));
test("days of a heading", () => { for (const [heading, days, rest] of cases.days) assert.deepEqual(daysOf(heading), [days, rest], heading); });
test("a note is read", () => {
  for (const [text, now] of cases.parse) {
    const p = parse(text);
    assert.deepEqual({ ...p, sections: p.sections.map((s) => ({ ...s, rows: s.rows.map(({ at, from, of, ...r }) => r) })) }, now, text);
  }
});
test("the rows of a day", () => { for (const [text, day, keys] of cases.on) assert.deepEqual(rowsOn(parse(text).sections, day).map((r) => r.key), keys); });
test("a change", () => { for (const [text, op, now] of cases.apply) assert.equal(apply(text, op), now, JSON.stringify(op)); });
test("a row that is there twice", () => assert.deepEqual(parse("- a\n- a\n").sections[0].rows.map((r) => [r.from, r.at, r.of]), [["", 0, 2], ["", 1, 2]]));
test("what waits is shown", () => {
  const data = { panels: [{ path: "panels/a.md", name: "a", text: "- 08:00 x\n", done: { "2026-12-27": ["y"] } }, { path: "panels/b.md", name: "b", text: "", done: {} }] };
  const now = overlay(data, [{ action: "tick", body: { name: "a", day: "2026-12-27", key: "08:00 x", on: true } }, { action: "edit", body: { path: "panels/a.md", do: "edit", line: "- 08:00 x", from: "", at: 0, of: 1, text: "- 09:00 x" } },
    { action: "edit", refused: "x", body: { path: "panels/a.md", do: "add", heading: "", text: "- no" } }, { action: "trash", body: { path: "panels/b.md" } }]);
  assert.deepEqual(now.panels.map((p: any) => [p.text, p.done]), [["- 09:00 x\n", { "2026-12-27": ["y", "09:00 x"] }]]);
  assert.equal(data.panels[0].done["2026-12-27"].length, 1);
});
test("small things", () => {
  const rows = parse("- 08:00-09:00 a\n- 10:00 b\n- c\n").sections[0].rows;
  assert.deepEqual(["07:00", "08:30", "09:30", "23:00"].map((x) => currentRow(rows, x)), [-1, 0, -1, 1]);
  const night = parse("- 07:30 up\n- 23:30-07:30 sleep\n- 22:00-24:00 book\n").sections[0].rows.sort((a, b) => (a.time! < b.time! ? -1 : 1));
  assert.deepEqual(["02:00", "07:29", "07:30", "23:00", "23:45"].map((x) => currentRow(night, x, night)), [2, 2, 0, 1, 2]);
  assert.equal(currentRow(night.slice(0, 2), "02:00", night), -1);  // tonight there is none
  assert.equal(night[1].end, "00:00");
  assert.deepEqual([weekdayOf("2026-12-28"), shift("2026-12-31", 1)], [0, "2027-01-01"]);
  const s = parse("## Mon-Fri\n## Sat\n").sections, short = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  assert.deepEqual([[5], [0, 1, 2, 3, 4], [1, 3], [], [0, 1, 2, 3, 4, 5, 6]].map((d) => headingFor(s, d, short)), ["## Sat", "## Mon-Fri", "## Tue Thu", "", ""]);
  assert.equal(listLine({ time: "08:00", end: "09:00", text: " a  b " }), "- 08:00-09:00 a b");
  assert.equal(tableLine(["a|b", ""]), "| a\\|b |  |");
});
test("a row found on the page is found in the note", () => {
  for (const [text] of cases.parse) for (const s of parse(text).sections) for (const r of s.rows) {
    const now = apply(text, { do: "edit", line: r.line, from: r.from, at: r.at, of: r.of, text: "- changed here" });
    assert.equal(now?.split("\n").filter((x) => x === "- changed here").length, 1, r.line);
  }
});
test("no line takes long", () => {
  const n = 20_000, start = Date.now();
  for (const x of ["## a" + " ".repeat(n) + "x", "## " + "#".repeat(n) + "x", "- " + " ".repeat(n), "- a" + " ".repeat(n) + "b", "|" + " ".repeat(n) + "x", "|" + "- ".repeat(n), "|" + "-|".repeat(n) + "x"]) parse(`${x}\n${x}\n`);
  assert.ok(Date.now() - start < 1500);
});
test("how late a row was ticked", () => {
  const by = (time: string, end: string, at: string, day = "2026-12-28") => lateBy({ time, end, date: "" }, day, at);
  assert.deepEqual([by("07:30", "", "10:04"), by("08:00", "", "08:00"), by("08:00", "", "07:00"), by("", "", "10:00"), by("08:00", "", "")], [154, null, null, null, null]);
  assert.deepEqual([by("09:00", "12:00", "11:00"), by("09:00", "12:00", "12:05"), by("23:55", "", "2026-12-29 00:30"), by("23:30", "07:30", "2026-12-29 08:00")], [null, 5, 35, 30]);
  assert.equal(lateBy({ time: "18:00", date: "2026-12-27" }, "2026-12-27", "2026-12-28 18:01"), 1441);
});
test("a tick that waits has its time", () => {
  const data = { panels: [{ path: "panels/a.md", name: "a", text: "", done: { d: ["x"] }, at: { d: { x: "08:00" } } }] }, send = (...bodies: any[]) => overlay(data, bodies.map((b) => ({ action: "tick", body: { name: "a", day: "d", ...b } }))).panels[0].at.d;
  assert.deepEqual([send({ key: "y", on: true, at: "09:00" }), send({ key: "x", on: true, at: "07:00" }), send({ key: "x", on: false }), send({ key: "x", on: true })], [{ x: "08:00", y: "09:00" }, { x: "07:00" }, {}, { x: "08:00" }]);
  assert.deepEqual(overlay({ panels: [{ name: "a", done: {} }] }, [{ action: "tick", body: { name: "a", day: "d", key: "y", on: true } }]).panels[0].at, { d: {} });
});
test("ticks follow a row whose words change, also before it is sent", () => {
  const go = (type: string, from: string, to: string) => { const data = { panels: [{ path: "panels/a.md", name: "a", text: `---\ntype: ${type}\n---\n- ${from}\n- 10:00 y\n`, done: { d: [from, "10:00 y"] }, at: { d: { [from]: "08:03" } } }] };
    const p = overlay(data, [{ action: "edit", body: { path: "panels/a.md", do: "edit", line: `- ${from}`, from: "", at: 0, of: 1, text: `- ${to}` } }]).panels[0]; return [p.done.d[0], p.at.d[to]]; };
  assert.deepEqual(go("day", "08:00 x", "09:00 z"), ["09:00 z", "08:03"]);
  assert.deepEqual(go("reminders", "2026-12-28 08:00 x", "2026-12-28 08:00 z"), ["2026-12-28 08:00 z", "08:03"]);
  assert.deepEqual(go("reminders", "2026-12-28 08:00 x", "2026-12-28 09:00 x"), ["2026-12-28 08:00 x", undefined]);
});
