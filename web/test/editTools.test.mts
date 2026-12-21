// Toolbar tools: "‸" is the cursor, "‹...›" the selection, in both input and expected output.
import { test } from "node:test";
import assert from "node:assert/strict";
import { applyTool, applySlash, applyEdit, diffEdit, mapPos, type ToolId } from "../src/lib/editTools.ts";

function parse(marked: string): [string, number, number] {
  const c = marked.indexOf("‸");
  if (c >= 0) return [marked.replace("‸", ""), c, c];
  const a = marked.indexOf("‹"), b = marked.indexOf("›");
  return [marked.replace("‹", "").replace("›", ""), a, b - 1];
}
function show(doc: string, anchor: number, head: number): string {
  const [a, b] = [Math.min(anchor, head), Math.max(anchor, head)];
  return a === b ? doc.slice(0, a) + "‸" + doc.slice(a) : doc.slice(0, a) + "‹" + doc.slice(a, b) + "›" + doc.slice(b);
}
function run(id: ToolId, marked: string, opts = {}): string {
  const [doc, from, to] = parse(marked);
  const e = applyTool(id, doc, from, to, opts);
  let last = -1;
  for (const c of e.changes) { assert.ok(c.from >= last && c.from <= c.to, "changes sorted, no overlap"); last = c.to; }
  return show(applyEdit(doc, e), e.selection.anchor, e.selection.head);
}
const eq = (id: ToolId, input: string, want: string) => assert.equal(run(id, input), want, `${id}: ${input}`);
const twice = (id: ToolId, input: string) => assert.equal(run(id, run(id, input)), input, `${id} twice: ${input}`);

// ---- wraps

test("bold: insert, wrap, unwrap", () => {
  eq("bold", "a ‸b", "a **‸**b");
  eq("bold", "a **‸**b", "a ‸b");
  eq("bold", "say ‹hi› now", "say **‹hi›** now");
  eq("bold", "say **‹hi›** now", "say ‹hi› now");
  eq("bold", "say ‹**hi**› now", "say ‹hi› now");
  eq("bold", "**bo‸ld** x", "bo‸ld x");
  eq("bold", "**two wo‸rds**", "two wo‸rds");
  eq("bold", "‸", "**‸**");
  eq("bold", "‹****›", "‸");
  twice("bold", "x ‹çok güzel› y");
});

test("italic: insert, wrap, unwrap", () => {
  eq("italic", "‸", "*‸*");
  eq("italic", "*‸*", "‸");
  eq("italic", "‹ağaç›", "*‹ağaç›*");
  eq("italic", "*‹ağaç›*", "‹ağaç›");
  eq("italic", "*ağ‸aç*", "ağ‸aç");
  twice("italic", "a ‹b c› d");
});

test("bold and italic do not break each other", () => {
  eq("italic", "**‹x›**", "***‹x›***");
  eq("italic", "***‹x›***", "**‹x›**");
  eq("bold", "***‹x›***", "*‹x›*");
  eq("bold", "*‹x›*", "***‹x›***");
  eq("italic", "**x‸y**", "***x‸y***");
  eq("bold", "***x‸y***", "*x‸y*");
  eq("italic", "‹**x**›", "***‹x›***");
  eq("italic", "**‸**", "***‸***");
});

test("stars that are not emphasis are left alone", () => {
  eq("bold", "a * b‸ * c", "a * b**‸** * c");
  eq("italic", "* item‸", "* item*‸*");
  eq("bold", "- **x** and y‸", "- **x** and y**‸**");
});

test("strike, code, wiki", () => {
  eq("strike", "‸", "~~‸~~");
  eq("strike", "~~‸~~", "‸");
  eq("strike", "‹eski›", "~~‹eski›~~");
  eq("strike", "~~‹eski›~~", "‹eski›");
  eq("strike", "‹~~eski~~›", "‹eski›");
  eq("code", "run ‸", "run `‸`");
  eq("code", "`a b‸ c` d", "a b‸ c d");
  eq("code", "`a` b‸ `c`", "`a` b`‸` `c`");
  eq("wiki", "see ‸", "see [[‸]]");
  eq("wiki", "see [[‸]]", "see ‸");
  eq("wiki", "see [[my no‸te]] x", "see my no‸te x");
  eq("wiki", "‹Günlük Not›", "[[‹Günlük Not›]]");
  eq("wiki", "[[‹Günlük Not›]]", "‹Günlük Not›");
  eq("wiki", "[[a]] b‸ [[c]]", "[[a]] b[[‸]] [[c]]");
  for (const id of ["strike", "code", "wiki"] as ToolId[]) twice(id, "x ‹şey› y");
});

test("wrap over two lines", () => {
  eq("bold", "‹a\nb›", "**‹a\nb›**");
});

// ---- line starts

test("each line tool: empty line, text, middle cursor, toggle off", () => {
  const marks: [ToolId, string][] = [["h1", "# "], ["h2", "## "], ["h3", "### "], ["task", "- [ ] "], ["bullet", "- "], ["numbered", "1. "], ["quote", "> "]];
  for (const [id, m] of marks) {
    eq(id, "‸", m + "‸");
    eq(id, "a\n‸\nb", `a\n${m}‸\nb`);
    eq(id, "ılık sü‸t", `${m}ılık süt‸`);
    eq(id, `${m}ılık sü‸t`, "ılık süt‸");
    eq(id, `${m}‸`, "‸");
  }
});

test("line marks replace each other", () => {
  eq("task", "- x‸", "- [ ] x‸");
  eq("bullet", "- [ ] x‸", "- x‸");
  eq("task", "- [x] done‸", "done‸");
  eq("numbered", "- x‸", "1. x‸");
  eq("bullet", "3. x‸", "- x‸");
  eq("h2", "# T‸", "## T‸");
  eq("h1", "### T‸", "# T‸");
  eq("quote", "## T‸", "> T‸");
  eq("h1", "> q‸", "# q‸");
});

test("indentation of list lines is kept", () => {
  eq("task", "  - x‸", "  - [ ] x‸");
  eq("bullet", "    a‸", "    - a‸");
  eq("bullet", "  - a‸", "  a‸");
  eq("numbered", "1. a\n  b‸", "1. a\n  1. b‸");
});

test("numbered goes on from the line above", () => {
  eq("numbered", "1. a\n2. b\nc‸", "1. a\n2. b\n3. c‸");
  eq("bullet", "\n‸x", "\n- x‸");
});

test("selection inside one line is kept", () => {
  eq("bullet", "a ‹bc› d", "- a ‹bc› d");
  eq("bullet", "- a ‹bc› d", "a ‹bc› d");
});

test("several lines", () => {
  eq("bullet", "‹a\nb\nc›", "‹- a\n- b\n- c›");
  eq("bullet", "‹- a\n- b\n- c›", "‹a\nb\nc›");
  eq("numbered", "‹a\nb\nc›", "‹1. a\n2. b\n3. c›");
  eq("task", "‹- a\nb›", "‹- [ ] a\n- [ ] b›");
  eq("bullet", "‹- a\nb›", "‹- a\n- b›");
  eq("bullet", "‹a\n\nb›", "‹- a\n\n- b›");
  eq("quote", "x\n‹a\nb\n›c", "x\n‹> a\n> b›\nc");
  eq("h2", "‹# a\n## b›", "‹## a\n## b›");
  eq("bullet", "  a‹b\n  cd›", "‹  - ab\n  - cd›");
});

// ---- blocks

test("code block", () => {
  eq("codeBlock", "‸", "```\n‸\n```");
  eq("codeBlock", "a\n‸\nb", "a\n```\n‸\n```\nb");
  eq("codeBlock", "text‸", "text\n```\n‸\n```");
  eq("codeBlock", "x\n‹a\nb›\ny", "x\n```\n‹a\nb›\n```\ny");
  eq("codeBlock", "x\na‹b\nc›d", "x\n```\n‹ab\ncd›\n```");
});

test("table", () => {
  eq("table", "‸", "| ‹Column› | Column |\n| --- | --- |\n|  |  |\n|  |  |");
  assert.equal(run("table", "‸", { tableHead: "Sütun" }), "| ‹Sütun› | Sütun |\n| --- | --- |\n|  |  |\n|  |  |");
  eq("table", "para‸", "para\n\n| ‹Column› | Column |\n| --- | --- |\n|  |  |\n|  |  |");
  eq("table", "‸\nnext", "| ‹Column› | Column |\n| --- | --- |\n|  |  |\n|  |  |\n\nnext");
});

test("rule", () => {
  eq("rule", "‸", "---\n‸");
  eq("rule", "‸\nnext", "---\n‸\nnext");
  eq("rule", "para‸", "para\n\n---\n‸");
  eq("rule", "pa‸ra\nnext", "para\n\n---\n‸\nnext");
});

// ---- slash menu and helpers

test("slash menu uses the same tools", () => {
  const go = (id: ToolId, marked: string, slash: string) => {
    const [doc, pos] = parse(marked);
    const from = pos - slash.length;
    const e = applySlash(id, doc, from, pos);
    assert.equal(e.changes.length, 1);
    return show(applyEdit(doc, e), e.selection.anchor, e.selection.head);
  };
  assert.equal(go("task", "a\n/ta‸", "/ta"), "a\n- [ ] ‸");
  assert.equal(go("h2", "/h2‸", "/h2"), "## ‸");
  assert.equal(go("codeBlock", "x\n/code‸\ny", "/code"), "x\n```\n‸\n```\ny");
  assert.equal(go("wiki", "/link‸", "/link"), "[[‸]]");
  assert.equal(go("rule", "/divider‸", "/divider"), "---\n‸");
  assert.equal(go("table", "/table‸", "/table"), "| ‹Column› | Column |\n| --- | --- |\n|  |  |\n|  |  |");
});

test("diffEdit and mapPos", () => {
  const e = diffEdit("abcdef", "abXYef", 3);
  assert.deepEqual(e.changes, [{ from: 2, to: 4, insert: "XY" }]);
  assert.equal(applyEdit("abcdef", e), "abXYef");
  const ch = [{ from: 0, to: 0, insert: "- " }, { from: 5, to: 7, insert: "" }];
  assert.equal(mapPos(0, ch), 2);
  assert.equal(mapPos(4, ch), 6);
  assert.equal(mapPos(6, ch), 7);
  assert.equal(mapPos(9, ch), 9);
});

test("reversed selection works like a normal one", () => {
  const e = applyTool("bold", "ab", 2, 0);
  assert.equal(applyEdit("ab", e), "**ab**");
});

test("review fixes: divider under text keeps a blank line, wraps hug the words", () => {
  assert.equal(applyEdit("Some text\n", applyTool("rule", "Some text\n", 10, 10)), "Some text\n\n---\n");
  assert.equal(applyEdit("say hello now", applyTool("bold", "say hello now", 4, 10)), "say **hello** now");
});
