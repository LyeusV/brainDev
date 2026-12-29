// Plan items that come again: the same days here and on the server (tests/suite/tasks/testRepeats.py reads the same cases).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { coming, daysOf, monthShift, remindOf, weeksOf, withRemind } from "../src/lib/repeats.ts";
const cases = JSON.parse(readFileSync(new URL("./repeatCases.json", import.meta.url), "utf8"));

test("the days of a repeat", () => {
  for (const c of cases) assert.deepEqual(daysOf({ every: c.every, day: c.day, skip: c.skip ?? [] }, c.since, c.until), c.days, JSON.stringify(c));
});

test("only what is not in a plan yet", () => {
  const r: any = { key: "a", every: "weekly", day: "2026-12-01", text: "x", remind: null, skip: [], checked: "2026-12-29", notes: "" };
  assert.deepEqual(Object.keys(coming([r], "2026-12-29", "2026-12-01", "2027-01-12")), ["2027-01-05", "2027-01-12"]);
  assert.deepEqual(Object.keys(coming([{ ...r, checked: "2026-12-28" }], "2026-12-29", "2026-12-01", "2027-01-04")), ["2026-12-29"]);
  assert.deepEqual(coming([r], "2026-12-29", "2026-11-01", "2026-11-30"), {});
});

test("months", () => {
  assert.deepEqual([weeksOf("2027-02").length, weeksOf("2027-02")[0][0], weeksOf("2027-02").at(-1)!.at(-1)], [4, "2027-02-01", "2027-02-28"]);
  assert.deepEqual([weeksOf("2027-01")[0][0], weeksOf("2027-01").at(-1)!.at(-1)], ["2026-12-28", "2027-01-31"]);
  assert.deepEqual([monthShift("2026-12", 1), monthShift("2027-01", -1), monthShift("2026-12", -24)], ["2027-01", "2026-12", "2024-12"]);
});

test("the notice of an item is a line of its notes", () => {
  assert.deepEqual([remindOf("remind: 7 days before\nx"), remindOf("a\n  - remind: 0"), remindOf("remind: soon"), remindOf("x remind: 7")], [7, 0, null, null]);
  assert.equal(withRemind("remind: 7 days before\nx", 1), "remind: 1 day before\nx");
  assert.equal(withRemind("remind: 7 days before\nx", null), "x");
  assert.equal(withRemind("", 0), "remind: 0 days before");
});
