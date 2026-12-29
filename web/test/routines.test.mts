// Routines (src/features/routines/routine.ts): the name of the note, what may be used, what waits to be sent.
import { test } from "node:test";
import assert from "node:assert/strict";
import { commandsOf, defOf, fresh, keyOf, overlay, pickTool, same } from "../src/features/routines/routine.ts";

test("the note's name is English letters and is used once", () => {
  assert.equal(keyOf("Sabah gazetesi", []), "sabahGazetesi");
  assert.equal(keyOf("İş ilanları: DevOps & Çağrı", []), "isIlanlariDevopsCagri");
  assert.equal(keyOf("Mail", ["mail", "Mail2"]), "mail3");
  assert.equal(keyOf("日本", []), "routine");
  assert.match(keyOf("x".repeat(90), []), /^[A-Za-z0-9]{1,60}$/);
});
test("commands are plain beginnings", () => {
  assert.deepEqual(commandsOf(" gh run list \n\ngh issue list\ngh run list"), ["gh run list", "gh issue list"]);
  for (const bad of ["gh run list; rm x", "gh *", "$(x)", "-x", "a|b"]) assert.equal(commandsOf(bad), null, bad);
});
test("a whole server, or some of its tools", () => {
  const all = ["read", "search", "send"];
  assert.deepEqual(pickTool(["web"], "Mail", "", all), ["web", "Mail"]);
  assert.deepEqual(pickTool(["web", "Mail"], "Mail", "", all), ["web"]);
  assert.deepEqual(pickTool(["Mail"], "Mail", "send", all), ["Mail/read", "Mail/search"]);
  assert.deepEqual(pickTool(["Mail/read", "Mail/search"], "Mail", "send", all), ["Mail"]);
  assert.deepEqual(pickTool(["Mail/read"], "Mail", "read", all), []);
  assert.deepEqual(pickTool(["Mail/read", "Mailer"], "Mail", "", all), ["Mailer"]);
});
test("the same routine", () => {
  const a = { ...fresh(), key: "a", name: "A", text: "x" };
  assert.ok(same(a, { ...a, on: true, why: "" } as any));
  for (const more of [{ text: "y" }, { may: ["web"] }, { writes: true }, { commands: ["ls"] }, { time: "10:00" }]) assert.ok(!same(a, { ...a, ...more }), JSON.stringify(more));
  assert.deepEqual(Object.keys(defOf({ ...a, on: true } as any)).length, 12);
});
test("what waits to be sent is shown", () => {
  const a = { ...fresh(), key: "a", name: "A", text: "x" }, data = { routines: [{ ...a, computer: "Pc", bad: false, path: "routines/a.md" }] };
  const op = (action: string, body: any) => ({ id: action, kind: "act", panel: "routines", action, body }) as any;
  const saved = overlay(data, [op("save", { routine: { ...a, key: "b", name: "B", time: "07:00" }, computer: "Pc" })]);
  assert.deepEqual(saved.routines.map((r: any) => [r.key, !!r.waits]), [["b", true], ["a", false]]);
  assert.deepEqual(overlay(data, [op("delete", { key: "a" })]).routines, []);
  assert.equal(data.routines.length, 1);
});
