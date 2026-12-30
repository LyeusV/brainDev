// node --test test/  (Node 22.6+: runs TypeScript directly). The n-th drawn task box must map to the n-th task line.
import { test } from "node:test";
import assert from "node:assert/strict";
import { marked } from "marked";
import { taskLines, flipTask, prepare, pageOf, keepGaps, fileUrl, mediaOf, withPicture } from "../src/lib/mdTasks.ts";
import { kindOf, partOf } from "../src/lib/kept.ts";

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

test("tabs, equal lines, a quote without its mark: the box is the line it stands on", () => {
  const trip = "- [ ] trip\n\t- [ ] ticket\n\t\t- [ ] print\n\t\t- [ ] pay\n\t- [ ] hotel\n\t\t- [ ] pay\n- [ ] house\n";
  assert.deepEqual(taskLines(trip), [0, 1, 2, 3, 4, 5, 6]);
  assert.deepEqual(taskLines("- [ ] a\n> -   [ ] b\n\t- [x] c\n> - [x] d\n> 1. [ ] e\n\t- [ ] f\n"), [0, 1, 2, 3, 4, 5]);
});

test("a note's page that begins with a line of its own: drawn and ticked alike", () => {
  const body = pageOf("# shopping\n---\n- [ ] milk\n\n---\n- [ ] bread\n", "shopping").body;
  assert.equal(body.split("\n")[0], "---");
  assert.deepEqual(taskLines(body, false), [1, 4]);
  assert.equal(marked.parser(marked.lexer(prepare(body, false))).split("data-task").length - 1, 2);
});

test("flip", () => {
  assert.equal(flipTask("- [ ] a"), "- [x] a");
  assert.equal(flipTask("  * [X] b"), "  * [ ] b");
  assert.equal(flipTask("plain"), "plain");
});

test("a label in a table, code under a step and in a quote", () => {
  assert.ok(prepare("| [[two\\|label]] | [[a#h\\|b]] |").startsWith('| <a href="#" data-wiki="two">label</a> | <a href="#" data-wiki="a">b</a> |'));
  assert.ok(prepare("[[a#h]] [[a b|c]]").includes('data-wiki="a">a</a> <a href="#" data-wiki="a b">c</a>'));
  for (const code of ["1. Do\n   ```bash\n   if [[ -f x ]]; then\n   ```\n", "> ```\n> [[z]]\n> ```\n", "- ```\n  [[z]]\n  ```\n"]) {
    assert.equal(prepare(code), code);
    assert.ok(prepare(code + "[[after]]").includes('data-wiki="after"'));
  }
});

test("wiki links inside code stay as written", () => {
  const out = prepare("a [[x]] `[[y]]` b\n```\n[[z]]\n```\n[[w|W]]");
  assert.ok(out.includes('data-wiki="x"'));
  assert.ok(out.includes("`[[y]]`"));
  assert.ok(out.includes("\n[[z]]\n"));
  assert.ok(out.includes('data-wiki="w">W</a>'));
});

test("[[file.pdf]] and [[picture.png]] are addresses of files, any other name is a note's", () => {
  assert.equal(prepare("![[a b.pdf]] ![[note]]"), '<a href="#" data-wiki="a b.pdf">a b.pdf</a> !<a href="#" data-wiki="note">note</a>');
  assert.equal(prepare("[[x.PDF#page=3|p. 3]] [[n#part]]"), '<a href="#" data-wiki="x.PDF" data-part="page=3">p. 3</a> <a href="#" data-wiki="n">n</a>');
  assert.equal(fileUrl("ödev 1.pdf", "notes/a.md", "page=3"), "/api/files/raw?name=%C3%B6dev+1.pdf&from=notes%2Fa.md#page=3");
  assert.equal(fileUrl("x.png", "", "page=3\"onclick"), "/api/files/raw?name=x.png&from=");
  for (const other of ["note", "costs.csv", "a.pdf.md", "slides.pptx", "x.html", "x.svg"]) assert.equal(fileUrl(other, ""), "");
});

test("a note's page: properties apart, the title's own line not drawn twice", () => {
  const task = "---\ntype: task\ndue: 2026-12-24\ndone:\n---\n# Ship it\n\n## Notes\nx\n";
  assert.deepEqual(pageOf(task, "Ship it"), { props: [["type", "task"], ["due", "2026-12-24"]], body: "\n## Notes\nx\n", heading: true });
  assert.equal(pageOf("# 2026-12-22\n\n- [ ] a\n", "plan-2026-12-22").body, "\n- [ ] a\n");
  assert.equal(pageOf("# try Mobile\nok", "tryMobile").body, "ok");
  assert.deepEqual(pageOf("# Open Threads\ntext\n", "threads"), { props: [], body: "# Open Threads\ntext\n", heading: false });
  assert.deepEqual(pageOf("", "note-abcd1234"), { props: [], body: "", heading: false });
});

test("empty lines between blocks are drawn as written; one stays a normal paragraph gap", () => {
  const gaps = (text: string) => marked.parser(keepGaps(marked.lexer(text))).split('class="gap"').length - 1;
  assert.equal(gaps("a\n\nb"), 0);
  assert.equal(gaps("a\n\n\n\nb"), 2);
  assert.equal(gaps("a\n  \n\t\n\nb"), 2);
  assert.equal(gaps("# h\ntext"), 0);
  assert.equal(gaps("# h\n\n\ntext"), 1);
  assert.equal(gaps("- a\n\n\n\nb"), 2);
  assert.equal(gaps("```\nx\n\n\n\ny\n```\n\nb\n\n\n"), 0);
  assert.match(marked.parser(keepGaps(marked.lexer("[t][r]\n\n\nb\n\n[r]: https://e.org"))), /href="https:\/\/e.org"/);
});

test("a picture is drawn as a picture, with its width; other embeds stay links; in code as written", () => {
  assert.equal(prepare("![[a b.png]]"), "![a b.png](a%20b.png)");
  assert.equal(prepare("![[x/p(1).JPG|300]]"), "![x/p(1).JPG\\|300](x%2Fp%281%29.JPG)");
  assert.ok(prepare("![[note]]").includes('data-wiki="note"'));
  assert.equal(prepare("`![[a.png]]`"), "`![[a.png]]`");
  const html = marked.parse(prepare("![[a.png|300]]\n**next** line")) as string;
  assert.ok(html.includes('src="a.png"') && html.includes('alt="a.png|300"') && html.includes("<strong>next</strong>"));
});

test("a video or sound is written as a picture and gets its player; a link to one opens it", () => {
  assert.equal(prepare("![[my film.MP4|300]]"), "![my film.MP4\\|300](my%20film.MP4)");
  assert.equal(marked.parseInline(prepare("![[my film.MP4|300]] ![say](a/b.ogg)")), '<video src="my%20film.MP4" title="my film.MP4|300"></video> <audio src="a/b.ogg" title="say"></audio>');
  assert.equal(marked.parseInline('![x" onerror="y](a.mp3)'), '<audio src="a.mp3" title="x&quot; onerror=&quot;y"></audio>');
  assert.equal(fileUrl("a.mp4", "n.md"), "/api/files/raw?name=a.mp4&from=n.md");
  assert.deepEqual(["a.mp4", "b.OPUS", "c.jpg", "d.pdf", "e.svg", "mp4"].map(mediaOf), ["video", "audio", "image", "", "", ""]);
});

test("what a phone or a computer gives as a file is known by its name, else by its type", () => {
  const kind = (name: string, type = "") => { const k = kindOf({ name, type }); return k && k.kind + k.end; };
  assert.deepEqual([kind("IMG_1.JPEG"), kind("VID.MOV", "video/quicktime"), kind("voice", "audio/x-m4a"), kind("rec.weba", "audio/webm"), kind("blob", "image/png"), kind("x.pdf", "application/pdf"), kind("x.svg", "image/svg+xml"), kind("x.docx")],
    ["image.jpeg", "video.mov", "audio.m4a", null, "image.png", null, null, null]);
});

test("the part of a file a player asks for", () => {
  assert.deepEqual([partOf("bytes=0-", 10), partOf("bytes=2-4", 10), partOf("bytes=5-99", 10), partOf("bytes=10-", 10), partOf("bytes=5-2", 10), partOf(null, 10), partOf("bytes=0-1,3-4", 10)],
    [[0, 9], [2, 4], [5, 9], null, null, null, null]);
});

test("an older card shows the picture its frontmatter names, once", () => {
  assert.equal(withPicture("# t\n", "a.jpg"), "# t\n\n![[a.jpg]]\n");
  assert.equal(withPicture("# t\n![[a.jpg]]\n", "a.jpg"), "# t\n![[a.jpg]]\n");
  assert.equal(withPicture("# t\n![[a.jpg|300]]\n", "a.jpg"), "# t\n![[a.jpg|300]]\n");
  assert.equal(withPicture("# t\n", "a.mp4"), "# t\n\n![[a.mp4]]\n");
  for (const file of ["", "a.pdf", "a.svg"]) assert.equal(withPicture("# t\n", file), "# t\n");
});
