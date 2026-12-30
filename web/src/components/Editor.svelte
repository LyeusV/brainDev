<script lang="ts">
  // CodeMirror 6 markdown editor. Colors come from the theme's CSS variables; the tool logic is in lib/editTools.ts.
  import { onMount } from "svelte";
  import { EditorView, keymap, drawSelection, highlightSpecialChars, placeholder as cmPlaceholder } from "@codemirror/view";
  import { EditorState, Prec, type Extension } from "@codemirror/state";
  import { history, historyField, historyKeymap, defaultKeymap, indentWithTab, redo, redoDepth, undo, undoDepth } from "@codemirror/commands";
  import { markdown, markdownLanguage } from "@codemirror/lang-markdown";
  import { syntaxHighlighting, HighlightStyle } from "@codemirror/language";
  import { autocompletion, completionKeymap, type CompletionContext, type Completion } from "@codemirror/autocomplete";
  import { tags } from "@lezer/highlight";
  import { t } from "../lib/i18n";
  import { applyTool, applySlash, diffEdit, type ToolId, type Edit } from "../lib/editTools";
  import { errorText } from "../lib/i18n";
  import { OUTSIDE } from "../lib/outside";
  import { sendPicture } from "../lib/pictures";
  import { kindOf } from "../lib/kept";
  import { show } from "../lib/toast.svelte";

  let { value, onChange, onSave, focus = false, placeholder = "", autofocusEnd = true, compact = false, onSubmit = null, picturesPrivate = false, onLate, past }: {
    value: string; onChange: (text: string) => void; onSave: () => void; focus?: boolean; placeholder?: string; autofocusEnd?: boolean;
    onSubmit?: (() => void) | null;  // Ctrl+Enter (else CodeMirror's own: a new line)
    picturesPrivate?: boolean;  // where a pasted picture goes: private/attachments/
    onLate: (insert: string, at: number, was: string) => void;  // a picture arrived after this editor closed: its text, the place in the last text
    past?: { state?: any };  // what was typed since the note was opened, over several times of writing: Undo goes back through it
    compact?: boolean;  // in a popup: smaller, toolbar at the top of the popup
  } = $props();
  let host: HTMLDivElement;
  let bar: HTMLDivElement;
  let view: EditorView | null = null;
  let focused = $state(false);
  let dock = $state<number | null>(null);   // px from the layout bottom while docked above the on-screen keyboard
  let back = $state(0), forth = $state(0);  // steps that can be undone, done again
  let active = $state(0);                   // roving tabindex in the toolbar

  const MONO = "ui-monospace, 'Cascadia Code', Consolas, monospace";
  const BAR_H = 52;
  const theme = EditorView.theme({
    "&": { backgroundColor: "transparent", color: "var(--c-text)", fontSize: "16px" },  // no box: the page itself is written on
    "&.cm-focused": { outline: "none" },
    ".cm-scroller": { fontFamily: "inherit", lineHeight: "1.65" },
    ".cm-content": { padding: "10px 0", minHeight: "50vh", caretColor: "var(--c-primary)" },
    ".cm-line": { padding: "0 2px" },
    ".cm-placeholder": { color: "var(--c-textMuted)" },
    ".cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection": { backgroundColor: "#6E57E0 !important" },
    ".cm-line::selection, .cm-line ::selection": { color: "#fff !important" },
    ".cm-cursor": { borderLeftColor: "var(--c-primary)", borderLeftWidth: "2px" },
    ".cm-tooltip": { backgroundColor: "var(--c-bgAlt) !important", color: "var(--c-text) !important", border: "1px solid var(--c-border)",
      borderRadius: "var(--corner)", boxShadow: "0 8px 24px rgba(0, 0, 0, 0.25)", overflow: "hidden" },
    ".cm-tooltip-autocomplete > ul": { fontFamily: "inherit", maxHeight: "16rem" },
    ".cm-tooltip-autocomplete > ul > li": { padding: "0.45rem 0.8rem !important", color: "var(--c-text)" },
    ".cm-tooltip-autocomplete > ul > li[aria-selected]": { backgroundColor: "var(--c-primarySoft) !important", color: "var(--c-primary) !important" },
    ".cm-completionLabel": { fontFamily: MONO, fontWeight: "600" },
    ".cm-completionDetail": { color: "var(--c-textMuted)", fontStyle: "normal", marginLeft: "0.8rem" },
    ".cm-completionMatchedText": { textDecoration: "none", color: "var(--c-primary)" },
    ".cm-completionIcon": { display: "none" },
  });
  const style = HighlightStyle.define([
    { tag: tags.heading1, fontSize: "1.45em", fontWeight: "700" },
    { tag: tags.heading2, fontSize: "1.25em", fontWeight: "700" },
    { tag: tags.heading3, fontSize: "1.1em", fontWeight: "700" },
    { tag: [tags.heading4, tags.heading5, tags.heading6], fontWeight: "700" },
    { tag: tags.strong, fontWeight: "700" },
    { tag: tags.emphasis, fontStyle: "italic" },
    { tag: tags.strikethrough, textDecoration: "line-through" },
    { tag: tags.monospace, fontFamily: MONO, fontSize: "0.9em" },
    { tag: [tags.link, tags.url], color: "var(--c-primary)" },
    { tag: [tags.processingInstruction, tags.meta, tags.contentSeparator, tags.quote], color: "var(--c-textMuted)" },
  ]);

  // Toolbar: groups split by a thin line. Labels stay plain text (no icons, no special characters).
  type Btn = { id: ToolId; label: string; key: string; short?: string };
  const GROUPS: Btn[][] = [
    [{ id: "h1", label: "H1", key: "md.h1" }, { id: "h2", label: "H2", key: "md.h2" }, { id: "h3", label: "H3", key: "md.h3" }],
    [{ id: "bold", label: "B", key: "md.bold", short: "B" }, { id: "italic", label: "I", key: "md.italic", short: "I" },
      { id: "strike", label: "S", key: "md.strike" }, { id: "code", label: "</>", key: "md.code", short: "E" }, { id: "wiki", label: "[[ ]]", key: "md.wiki", short: "K" }],
    [{ id: "task", label: "[ ]", key: "md.task" }, { id: "bullet", label: "-", key: "md.list" }, { id: "numbered", label: "1.", key: "md.numbered" },
      { id: "quote", label: ">", key: "md.quote" }],
    [{ id: "codeBlock", label: "```", key: "md.codeBlock" }, { id: "table", label: "|#|", key: "md.insertTable" }, { id: "rule", label: "---", key: "md.rule" }],
  ];
  const BUTTONS = GROUPS.flat();
  const STEPS = [{ run: undo, key: "md.undo", short: "Z", d: "M9 7L4 12l5 5M4 12h10a5 5 0 0 1 0 10h-2" }, { run: redo, key: "md.redo", short: "Y", d: "M15 7l5 5-5 5M20 12H10a5 5 0 0 0 0 10h2" }];
  const count = (s: EditorState) => { back = undoDepth(s); forth = redoDepth(s); };
  const MOD = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.userAgent) ? "Cmd" : "Ctrl";
  const title = (b: Btn) => t(b.key) + (b.short ? ` (${MOD}+${b.short})` : "");

  function apply(v: EditorView, e: Edit, userEvent = "input") {
    v.dispatch({ changes: e.changes, selection: e.selection, scrollIntoView: true, userEvent });
  }
  function run(id: ToolId, v: EditorView | null = view): boolean {
    if (!v) return false;
    const { from, to } = v.state.selection.main;
    apply(v, applyTool(id, v.state.doc.toString(), from, to, { tableHead: t("md.tableHead") }));
    v.focus();
    return true;
  }

  // Notion-like: "/" at the start of a line lists the blocks; picking one replaces the "/word" and runs the same tool.
  const SLASH: [string, ToolId, string][] = [
    ["h1", "h1", "md.h1"], ["h2", "h2", "md.h2"], ["h3", "h3", "md.h3"], ["task", "task", "md.task"], ["list", "bullet", "md.list"],
    ["numbered", "numbered", "md.numbered"], ["quote", "quote", "md.quote"], ["link", "wiki", "md.wiki"],
    ["code", "codeBlock", "md.codeBlock"], ["table", "table", "md.insertTable"], ["divider", "rule", "md.rule"],
  ];
  function slash(ctx: CompletionContext) {
    const word = ctx.matchBefore(/\/\w*/);
    if (!word) return null;
    const line = ctx.state.doc.lineAt(word.from);
    if (line.text.slice(0, word.from - line.from).trim()) return null;  // only at the start of a line
    const options: Completion[] = SLASH.map(([name, id, key]) => ({
      label: "/" + name, detail: t(key),
      apply: (v: EditorView, _c: Completion, from: number, to: number) =>
        apply(v, applySlash(id, v.state.doc.toString(), from, to, { tableHead: t("md.tableHead") }), "input.complete"),
    }));
    return { from: word.from, options, validFor: /^\/\w*$/ };
  }

  // Mobile: dock the toolbar on top of the on-screen keyboard. The keyboard shows as a visual viewport much lower
  // than the tallest one seen at this width (a width change means rotation or zoom, so the baseline restarts).
  let baseH = 0, baseW = 0;
  const coarse = typeof matchMedia !== "undefined" && matchMedia("(pointer: coarse)").matches;
  function place() {
    const vv = window.visualViewport;
    if (!vv) return;
    if (window.innerWidth !== baseW) { baseW = window.innerWidth; baseH = vv.height; }
    baseH = Math.max(baseH, vv.height);
    const keyboard = coarse && focused && Math.abs(vv.scale - 1) < 0.05 && vv.height < baseH * 0.8;
    dock = keyboard ? Math.max(0, window.innerHeight - (vv.offsetTop + vv.height)) : null;
  }

  // A picture, video or sound pasted, dropped or chosen: it is sent first, then its text goes where the cursor was (typing goes on meanwhile).
  let picker: HTMLInputElement | undefined = $state();
  let sending = $state(0);  // how many are on their way
  let places: { at: number }[] = [];
  let last = "";  // the text when this editor closed
  function pictures(v: EditorView, data: DataTransfer | null, at: number): boolean {
    const all = [...(data?.files ?? [])];
    return !data?.getData("text/plain") && putFiles(v, all, at);  // copied cells and text also carry a picture
  }
  function putFiles(v: EditorView, all: File[], at: number): boolean {
    const files = all.filter(kindOf);
    if (files.length < all.length) show(t("error.notImage"), "error");
    if (!files.length) return all.length > 0;
    const place = { at }, toPrivate = picturesPrivate, late = onLate;
    places.push(place);
    (async () => {
      for (const file of files) {
        let insert: string;
        sending++;
        try { insert = await sendPicture(file, toPrivate) + "\n"; } catch (e) { show(errorText(e), "error"); continue; } finally { sending--; }
        const from = place.at, after = places.filter((x, i) => x.at > from || (x.at === from && i > places.indexOf(place)));
        if (view === v) {  // the cursor that still stands there goes behind the picture: its caption is typed next
          const cursor = v.state.selection.main, here = cursor.empty && cursor.head === from;
          v.dispatch({ changes: { from, insert }, ...(here ? { selection: { anchor: from + insert.length } } : {}),
            userEvent: "input.paste", scrollIntoView: true });
        } else { late(insert, from, last); last = last.slice(0, from) + insert + last.slice(from); }
        place.at = from + insert.length;
        for (const x of after) if (view !== v || x.at === from) x.at += insert.length;  // pasted later: it stands behind this one
      }
      places = places.filter((x) => x !== place);
    })();
    return true;
  }

  function barKeys(e: KeyboardEvent) {
    const n = BUTTONS.length + STEPS.length + 1;
    const next = e.key === "ArrowRight" ? active + 1 : e.key === "ArrowLeft" ? active - 1 : e.key === "Home" ? 0 : e.key === "End" ? n - 1 : null;
    if (next === null) { if (e.key === "Escape") { e.preventDefault(); view?.focus(); } return; }
    e.preventDefault();
    active = (next + n) % n;
    bar.querySelectorAll<HTMLButtonElement>("button")[active]?.focus();
  }

  onMount(() => {
    const extensions: Extension[] = [
      Prec.high(keymap.of([
        { key: "Mod-b", run: (v) => run("bold", v) }, { key: "Mod-i", run: (v) => run("italic", v) },
        { key: "Mod-e", run: (v) => run("code", v) }, { key: "Mod-k", run: (v) => run("wiki", v) },
        { key: "Mod-s", preventDefault: true, run: () => { onSave(); return true; } },
        { key: "Mod-Enter", preventDefault: true, run: () => { if (!onSubmit) return false; onSubmit(); return true; } },
      ])),
      history(), drawSelection(), highlightSpecialChars(), EditorState.allowMultipleSelections.of(false),
      markdown({ base: markdownLanguage }),   // GFM; its keymap continues lists on Enter and ends them on an empty item
      syntaxHighlighting(style), theme, EditorView.lineWrapping,
      autocompletion({ icons: false }),
      EditorState.languageData.of(() => [{ autocomplete: slash }]),
      keymap.of([...completionKeymap, ...defaultKeymap, ...historyKeymap, indentWithTab]),
      EditorView.contentAttributes.of({ spellcheck: "true", autocapitalize: "sentences" }),
      EditorView.scrollMargins.of(() => (dock !== null ? { bottom: BAR_H + 8 } : null)),
      EditorView.domEventHandlers({   // Ctrl+K here is the wiki link, not the page's search shortcut
        keydown: (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") e.stopPropagation(); return false; },
        paste: (e, v) => { if (!pictures(v, e.clipboardData, v.state.selection.main.to)) return false; e.preventDefault(); return true; },
        drop: (e, v) => { if (!pictures(v, e.dataTransfer, v.posAtCoords({ x: e.clientX, y: e.clientY }) ?? v.state.selection.main.to)) return false; e.preventDefault(); return true; },
      }),
      EditorView.updateListener.of((u) => {
        if (u.docChanged) for (const x of places) x.at = u.changes.mapPos(x.at, -1);  // before what is typed there meanwhile
        count(u.state);
        if (u.docChanged && !outside) onChange(u.state.doc.toString());
        if (u.focusChanged) { focused = u.view.hasFocus; place(); }
      }),
    ];
    if (placeholder) extensions.push(cmPlaceholder(placeholder));
    let state: EditorState | undefined;
    if (past?.state) try { state = EditorState.fromJSON(past.state, { extensions }, { history: historyField }); } catch { /* it begins anew */ }
    view = new EditorView({ parent: host, state: state ?? EditorState.create({ doc: value, extensions }) });
    follow(value);  // changed since, by a tick or another device
    count(view.state);
    if (focus) {
      view.focus();
      if (autofocusEnd) view.dispatch({ selection: { anchor: view.state.doc.length }, scrollIntoView: true });
    }
    const vv = window.visualViewport;
    vv?.addEventListener("resize", place); vv?.addEventListener("scroll", place);
    window.addEventListener("resize", place);
    place();
    return () => {
      vv?.removeEventListener("resize", place); vv?.removeEventListener("scroll", place);
      window.removeEventListener("resize", place);
      if (past) past.state = view!.state.toJSON({ history: historyField });
      last = view!.state.doc.toString();
      view!.destroy();
      view = null;
    };
  });

  // A reload from outside (another version of the note). CodeMirror keeps "\n" only: a CRLF file is the same text,
  // and the reload itself is no edit (outside: no onChange, so opening never marks the note changed).
  let outside = false;
  $effect(() => follow(value));
  function follow(now: string): void {
    const text = now.replace(/\r\n?/g, "\n");
    if (view && text !== view.state.doc.toString()) {
      outside = true;
      try { view.dispatch({ changes: diffEdit(view.state.doc.toString(), text, 0).changes, annotations: OUTSIDE }); } finally { outside = false; }
    }
  }
</script>

<div class="wrap" class:compact>
<div class="slot" class:away={dock !== null}>
  <!-- pointerdown/mousedown preventDefault: a tap never moves focus or the selection out of the editor -->
  <div class="toolRow" class:docked={dock !== null} style:bottom={dock !== null ? `${dock}px` : null} style:--barH={`${BAR_H}px`}
    role="toolbar" aria-label={t("md.toolbar")} tabindex="-1" bind:this={bar} onkeydown={barKeys}
    onpointerdown={(e) => { if (e.pointerType === "mouse") e.preventDefault(); }} onmousedown={(e) => e.preventDefault()}>
    {#each STEPS as s, i}
      <button type="button" class="step" title={`${t(s.key)} (${MOD}+${s.short})`} aria-label={t(s.key)} aria-disabled={!(i ? forth : back)} tabindex={i === active ? 0 : -1}
        onpointerdown={(e) => e.preventDefault()} onmousedown={(e) => e.preventDefault()} onclick={() => { active = i; if (view) s.run(view); }}>
        <svg viewBox="0 0 24 26" width="18" height="18" aria-hidden="true"><path d={s.d} stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
    {/each}
    <button type="button" class="step" class:busy={sending > 0} title={t(sending ? "md.sending" : "md.media")} aria-label={t("md.media")} aria-busy={sending > 0} tabindex={active === STEPS.length ? 0 : -1}
      onpointerdown={(e) => e.preventDefault()} onmousedown={(e) => e.preventDefault()} onclick={() => { active = STEPS.length; picker?.click(); }}>
      <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="M4 5h16v14H4zM4 16l4.5-4.5 4 4L15 13l5 4M15.5 9.5h.01" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
    <input class="picker" type="file" multiple accept="image/*,video/*,audio/*" tabindex="-1" aria-hidden="true" bind:this={picker}
      onchange={(e) => { const all = [...(e.currentTarget.files ?? [])]; e.currentTarget.value = ""; if (view) { putFiles(view, all, view.state.selection.main.to); view.focus(); } }} />
    {#each GROUPS as group}
      <span class="sep" aria-hidden="true"></span>
      {#each group as b}
        {@const i = STEPS.length + 1 + BUTTONS.indexOf(b)}
        <button type="button" class={b.id} title={title(b)} aria-label={title(b)} tabindex={i === active ? 0 : -1}
          onpointerdown={(e) => e.preventDefault()} onmousedown={(e) => e.preventDefault()}
          onclick={() => { active = i; run(b.id); }}>{b.label}</button>
      {/each}
    {/each}
  </div>
</div>
<div class="editor" bind:this={host}></div>
</div>

<style>
  .slot { position: sticky; top: calc(var(--headH, 57px) + var(--barH, 0px) + 0.2rem); z-index: 3; margin-bottom: 0.5rem; }
  .slot.away { height: 0; margin: 0; }  /* the bar is at the keyboard: no empty strip where it was */
  .toolRow { display: flex; flex-wrap: nowrap; align-items: center; gap: 0.25rem; overflow-x: auto; overscroll-behavior-x: contain;
    scrollbar-width: none; min-height: var(--barH); box-sizing: border-box; padding: 0.3rem; border-radius: var(--cornerL);
    background: var(--c-bgAlt); border: 1px solid var(--c-divider); }
  .toolRow.docked { position: fixed; left: 0; right: 0; border-radius: 0; border-width: 1px 0 0; z-index: 50;
    box-shadow: 0 4rem 0 var(--c-bgAlt);  /* some phones leave a strip between the page and the keyboard: the bar fills it */
    padding-left: max(0.3rem, env(safe-area-inset-left)); padding-right: max(0.3rem, env(safe-area-inset-right)); }
  .toolRow button { flex: 0 0 auto; min-width: 40px; min-height: 40px; padding: 0 0.55rem; border: 1px solid transparent; border-radius: var(--cornerS);
    background: transparent; color: var(--c-text); font: 600 0.9rem ui-monospace, Consolas, monospace; cursor: pointer;
    touch-action: manipulation; -webkit-tap-highlight-color: transparent; user-select: none; }
  .toolRow button:hover { background: var(--c-bg); border-color: var(--c-border); }
  .toolRow button:active { background: var(--c-primarySoft); color: var(--c-primary); }
  .toolRow button:focus-visible { outline: 2px solid var(--c-primary); outline-offset: -2px; }
  .toolRow .step { display: inline-flex; align-items: center; justify-content: center; } .toolRow .step[aria-disabled="true"] { opacity: 0.35; }
  .picker { display: none; }
  .toolRow .busy { color: var(--c-primary); animation: sending 1.2s ease-in-out infinite alternate; }
  @keyframes sending { to { opacity: 0.35; } }
  @media (prefers-reduced-motion: reduce) { .toolRow .busy { animation: none; } }
  .toolRow .bold { font-weight: 800; }
  .toolRow .italic { font-style: italic; }
  .toolRow .strike { text-decoration: line-through; }
  .sep { flex: 0 0 1px; align-self: stretch; margin: 0.6rem 0.15rem; background: var(--c-divider); }
  .editor :global(.cm-editor) { min-height: 50vh; }
  .compact .slot { top: 0; }
  .compact .editor :global(.cm-editor) { min-height: 9rem; }
  .compact .editor :global(.cm-content) { min-height: 9rem !important; }
</style>
