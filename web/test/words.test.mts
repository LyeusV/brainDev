import test from "node:test";
import assert from "node:assert/strict";
import { languageOf, outside, spoken } from "../src/lib/words.ts";
import { answers } from "../src/features/agent/chat.ts";

const NOTE = "---\ntags: [a]\n---\n# Plan **bugün**\n\nBir [site](https://a.example/x) ve [[projects/x|proje]] ile ![[foto.png]].\nİkinci `kod` satırı\n\n- [ ] süt al\n- [x] ekmek\n  - içinde\n\n1. bir\n2. iki\n\n```js\nlet a = 1;\n```\n\n| gün | iş |\n|---|---|\n| pzt | okul |\n\n> söz\n\nhttps://www.b.example/uzun/yol?q=1 😀";

test("for another app: no signs of Markdown, links with their address", () => {
  const out = outside(NOTE);
  assert.ok(out.startsWith("Plan bugün\n\nBir site (https://a.example/x) ve proje ile .\nİkinci kod satırı"), out);
  for (const part of ["- [ ] süt al", "- [x] ekmek", "- içinde", "1. bir\n2. iki", "let a = 1;", "gün | iş\npzt | okul", "söz", "https://www.b.example/uzun/yol?q=1"]) assert.ok(out.includes(part), part + "\n" + out);
  assert.ok(!/tags|```|\*\*|\[\[/.test(out), out);
});
test("aloud: no code, no addresses, no signs", () => {
  const all = spoken(NOTE).join(" | ");
  assert.ok(!/let a|https|\[|😀|\*|tags/.test(all), all);
  for (const part of ["Plan bugün", "Bir site ve proje ile", "süt al", "pzt, okul", "b.example"]) assert.ok(all.includes(part), part + "\n" + all);
});
test("aloud: pieces are short, and no word is lost", () => {
  const long = "Bir cümle daha geliyor. ".repeat(60) + "kelime ".repeat(200) + "x".repeat(700), out = spoken(long);
  assert.ok(out.every((p) => p.length <= 240 && p === p.trim() && p), JSON.stringify(out.map((p) => p.length)));
  assert.equal(out.join("").replace(/\s/g, ""), long.replace(/\s/g, ""));
  assert.deepEqual(spoken("```\nonly code\n```\n\n---\n"), []);
});
test("the language is told by the text", () => {
  assert.equal(languageOf("Bugün okula gittim ve ders vardı", "en"), "tr");
  assert.equal(languageOf("The tests pass and the page is ready", "tr"), "en");
  assert.equal(languageOf("npm 42", "tr"), "tr");
});
test("the buttons stand under the last text of a turn that is over", () => {
  const x = (key: string, k: any, more = {}) => ({ key, k, at: 1, text: key, ...more });
  const items = [x("1", "user"), x("2", "text"), x("3", "tool"), x("4", "text"), x("5", "end"), x("6", "user"), x("7", "text")];
  assert.deepEqual([...answers(items, true)], ["4"]);
  assert.deepEqual([...answers(items, false)], ["4", "7"]);
  assert.deepEqual([...answers([x("1", "user"), x("2", "text"), x("3", "user", { now: true }), x("4", "text"), x("5", "end")], false)], ["4"]);
});
