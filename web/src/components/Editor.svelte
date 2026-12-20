<script lang="ts">
  // CodeMirror 6 markdown editor. Colors come from the theme's CSS variables.
  import { onMount } from "svelte";
  import { EditorView, basicSetup } from "codemirror";
  import { markdown } from "@codemirror/lang-markdown";
  import { keymap } from "@codemirror/view";
  import { EditorState } from "@codemirror/state";
  import type { CompletionContext, Completion } from "@codemirror/autocomplete";
  import { t } from "../lib/i18n";

  let { value, onChange, onSave, focus = false }: { value: string; onChange: (text: string) => void; onSave: () => void; focus?: boolean } = $props();
  let host: HTMLDivElement;
  let view: EditorView | null = null;

  const theme = EditorView.theme({
    "&": { backgroundColor: "var(--c-bg)", color: "var(--c-text)", fontSize: "14px", borderRadius: "12px",
      border: "1px solid var(--c-border)", height: "100%" },
    "&.cm-focused": { outline: "none", borderColor: "var(--c-primary)" },
    ".cm-content": { fontFamily: "ui-monospace, 'Cascadia Code', Consolas, monospace", padding: "12px 4px", caretColor: "var(--c-primary)" },
    ".cm-gutters": { backgroundColor: "var(--c-bgAlt)", color: "var(--c-textMuted)", border: "none", borderRadius: "12px 0 0 12px" },
    ".cm-activeLine": { backgroundColor: "color-mix(in srgb, var(--c-primarySoft) 55%, transparent)" },
    ".cm-activeLineGutter": { backgroundColor: "var(--c-primarySoft)" },
    ".cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection": { backgroundColor: "var(--c-primarySoft) !important" },
    ".cm-cursor": { borderLeftColor: "var(--c-primary)" },
    ".cm-scroller": { overflow: "auto", lineHeight: "1.6" },
    ".cm-tooltip": { backgroundColor: "var(--c-bgAlt) !important", color: "var(--c-text) !important", border: "1px solid var(--c-border)",
      borderRadius: "10px", boxShadow: "0 8px 24px rgba(0, 0, 0, 0.25)", overflow: "hidden" },
    ".cm-tooltip-autocomplete > ul": { fontFamily: "inherit", maxHeight: "16rem" },
    ".cm-tooltip-autocomplete > ul > li": { padding: "0.35rem 0.7rem !important", color: "var(--c-text)" },
    ".cm-tooltip-autocomplete > ul > li[aria-selected]": { backgroundColor: "var(--c-primarySoft) !important", color: "var(--c-primary) !important" },
    ".cm-completionLabel": { fontFamily: "ui-monospace, 'Cascadia Code', Consolas, monospace", fontWeight: "600" },
    ".cm-completionDetail": { color: "var(--c-textMuted)", fontStyle: "normal", marginLeft: "0.8rem" },
    ".cm-completionMatchedText": { textDecoration: "none", color: "var(--c-primary)" },
    ".cm-completionIcon": { display: "none" },
  });

  // Line starts (put at the start of the line) and wraps (around the selection, cursor inside when none).
  type Tool = { label: string; title: string; line?: string; wrap?: [string, string] };
  const TOOLS: Tool[] = [
    { label: "H1", title: "md.h1", line: "# " }, { label: "H2", title: "md.h2", line: "## " },
    { label: "B", title: "md.bold", wrap: ["**", "**"] }, { label: "I", title: "md.italic", wrap: ["*", "*"] },
    { label: "[ ]", title: "md.task", line: "- [ ] " }, { label: "-", title: "md.list", line: "- " },
    { label: "1.", title: "md.numbered", line: "1. " }, { label: ">", title: "md.quote", line: "> " },
    { label: "[[ ]]", title: "md.wiki", wrap: ["[[", "]]"] }, { label: "</>", title: "md.code", wrap: ["`", "`"] },
  ];

  function use(tool: Tool) {
    if (!view) return;
    const { from, to } = view.state.selection.main;
    if (tool.line) {
      const line = view.state.doc.lineAt(from);
      const old = line.text.match(/^(#{1,6} |- \[[ xX]\] |[-*+] |\d+[.)] |> )/)?.[0] ?? "";
      view.dispatch({ changes: { from: line.from, to: line.from + old.length, insert: old === tool.line ? "" : tool.line } });
    } else if (tool.wrap) {
      const [a, b] = tool.wrap;
      view.dispatch({ changes: [{ from, insert: a }, { from: to, insert: b }],
        selection: { anchor: from + a.length, head: to + a.length } });
    }
    view.focus();
  }

  // Notion-like: "/" at the start of a line lists the same blocks; picking one replaces the "/word".
  const SLASH: [string, string, string][] = [
    ["h1", "md.h1", "# "], ["h2", "md.h2", "## "], ["task", "md.task", "- [ ] "], ["list", "md.list", "- "],
    ["numbered", "md.numbered", "1. "], ["quote", "md.quote", "> "], ["link", "md.wiki", "[[]]"],
    ["code", "md.codeBlock", "```\n\n```"], ["table", "md.table", "| a | b |\n| --- | --- |\n|  |  |"], ["divider", "md.rule", "---\n"],
  ];
  function slash(ctx: CompletionContext) {
    const word = ctx.matchBefore(/\/\w*/);
    if (!word) return null;
    const before = ctx.state.doc.lineAt(word.from);
    if (before.text.slice(0, word.from - before.from).trim()) return null;  // only at the start of a line
    const options: Completion[] = SLASH.map(([name, key, insert]) => ({
      label: "/" + name, detail: t(key), apply: (v: EditorView, _c: Completion, from: number, to: number) => {
        const cursor = insert === "[[]]" ? 2 : insert.startsWith("```") ? 4 : insert.length;
        v.dispatch({ changes: { from, to, insert }, selection: { anchor: from + cursor } });
      },
    }));
    return { from: word.from, options, validFor: /^\/\w*$/ };
  }

  onMount(() => {
    view = new EditorView({
      parent: host,
      doc: value,
      extensions: [
        basicSetup, markdown(), theme, EditorView.lineWrapping,
        EditorState.languageData.of(() => [{ autocomplete: slash }]),
        keymap.of([{ key: "Mod-s", preventDefault: true, run: () => { onSave(); return true; } }]),
        EditorView.updateListener.of((u) => { if (u.docChanged) onChange(u.state.doc.toString()); }),
      ],
    });
    if (focus) { view.focus(); view.dispatch({ selection: { anchor: view.state.doc.length } }); }
    return () => view?.destroy();
  });

  $effect(() => {  // a reload from outside (another version of the note)
    if (view && value !== view.state.doc.toString()) {
      view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value } });
    }
  });
</script>

<div class="toolbar" role="toolbar" aria-label={t("md.help")}>
  {#each TOOLS as tool}
    <button type="button" title={t(tool.title)} aria-label={t(tool.title)} onmousedown={(e) => e.preventDefault()} onclick={() => use(tool)}>{tool.label}</button>
  {/each}
</div>
<div class="editor" bind:this={host}></div>

<style>
  .toolbar { display: flex; flex-wrap: wrap; gap: 0.3rem; margin-bottom: 0.5rem; position: sticky; top: 60px; z-index: 2;
    background: var(--c-bgAlt); padding: 0.35rem; border-radius: 10px; border: 1px solid var(--c-border); }
  .toolbar button { min-width: 2.4rem; height: 2.2rem; border: 1px solid var(--c-border); border-radius: 8px; background: var(--c-bg);
    color: var(--c-text); font: 600 0.85rem ui-monospace, Consolas, monospace; cursor: pointer; }
  .toolbar button:active, .toolbar button:hover { border-color: var(--c-primary); color: var(--c-primary); }
  .editor { height: 100%; min-height: 60vh; }
  .editor :global(.cm-editor) { min-height: 60vh; }
</style>
