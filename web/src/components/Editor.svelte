<script lang="ts">
  // CodeMirror 6 markdown editor. Colors come from the theme's CSS variables.
  import { onMount } from "svelte";
  import { EditorView, basicSetup } from "codemirror";
  import { markdown } from "@codemirror/lang-markdown";
  import { keymap } from "@codemirror/view";

  let { value, onChange, onSave }: { value: string; onChange: (text: string) => void; onSave: () => void } = $props();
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
  });

  onMount(() => {
    view = new EditorView({
      parent: host,
      doc: value,
      extensions: [
        basicSetup, markdown(), theme, EditorView.lineWrapping,
        keymap.of([{ key: "Mod-s", preventDefault: true, run: () => { onSave(); return true; } }]),
        EditorView.updateListener.of((u) => { if (u.docChanged) onChange(u.state.doc.toString()); }),
      ],
    });
    return () => view?.destroy();
  });

  $effect(() => {  // a reload from outside (another version of the note)
    if (view && value !== view.state.doc.toString()) {
      view.dispatch({ changes: { from: 0, to: view.state.doc.length, insert: value } });
    }
  });
</script>

<div class="editor" bind:this={host}></div>

<style>
  .editor { height: 100%; min-height: 60vh; }
  .editor :global(.cm-editor) { min-height: 60vh; }
</style>
