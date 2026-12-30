<script lang="ts">
  // Quick note: a popup with the cursor already in the text and a place picker that remembers
  // the last choice. Nothing is made until something is typed; then it saves while you write (note-<today>.md).
  import { onDestroy, onMount } from "svelte";
  import { api } from "../lib/api";
  import { t, errorText } from "../lib/i18n";
  import { backCloses } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import { remember, recall } from "../lib/settings.svelte";
  import NoteEditor from "./NoteEditor.svelte";
  import { keep, forget, newId, onScreen } from "../lib/drafts";
  import { capture, drop, pending } from "../lib/queue";
  import { Writer, type Version } from "../lib/saver";
  import { addLater, putIn } from "../lib/pictures";

  let { places, start = null, onClose }: { places: { value: string; label: string }[]; onClose: (path: string) => void;
    start?: { text: string; target: string } | null } = $props();  // start: a text that waited to be sent, taken back

  const SAVE_MS = 700;
  // svelte-ignore state_referenced_locally
  const saved = start?.target ?? recall("quickPlace") ?? "notes";
  const known = () => places.some((p) => p.value === saved);  // the remembered place, if it still exists
  // svelte-ignore state_referenced_locally
  let place = $state(start || known() ? saved : "notes");
  let options = $derived(places.some((p) => p.value === place) ? places : [...places, { value: place, label: place }]);  // the list may not be here yet
  // svelte-ignore state_referenced_locally
  let text = $state(start?.text ?? "");
  let path = $state("");
  let writer: Writer<Version> | null = null;
  let sent = "";  // the text the server has
  let tried: string[] = [];  // texts sent to make it: one of them may have arrived
  let busy = $state(false);
  let failed = $state(false);
  const id = newId();  // a create that is sent twice makes one note
  let closing = false;
  let timer = 0;
  let dialog: HTMLDivElement | undefined = $state();

  let status = $derived(busy ? t("notes.saving") : failed ? t("notes.notSaved") : path && text === sent ? t("notes.allSaved") : "");

  function schedule() { clearTimeout(timer); timer = window.setTimeout(save, SAVE_MS); }
  $effect(() => { text; if (!closing) schedule(); });
  // Until the server has it, the text also stays in this browser (App.svelte sends it if this page goes away).
  $effect(() => {
    if (text === sent || (!path && !text.trim())) return;
    if (path) { forget("quick:" + id); keep("notes:" + path, { text, hash: writer!.hash }); }
    else keep("quick:" + id, { text, folder: place, id });
  });
  $effect(() => { if (!path) return; const name = "notes:" + path; onScreen(name, true); return () => onScreen(name, false); });
  onScreen("quick:" + id, true);  // no tab sends it while it is written here
  onDestroy(() => onScreen("quick:" + id, false));
  function clean() { forget("quick:" + id); drop(id); if (path) forget("notes:" + path); }

  // A picture that arrives after the popup closed: into the note it made; none was made (only the picture): into a new one.
  function latePicture(insert: string, at: number, was: string) {
    if (path) addLater("notes", path, insert, (now) => putIn(now, was, at, insert));
    else capture({ kind: "note", text: insert, note: "", target: place }).catch((e) => show(errorText(e), "error"));
  }

  // One save at a time; what is typed meanwhile goes in the next one.
  async function save(): Promise<void> {
    if (busy) { schedule(); return; }
    const now = text;
    if (now === sent || (!path && !now.trim())) return;
    busy = true;
    if (!writer) tried = [...tried, now];
    try {
      const n = writer ? await writer.save(now) : await api.act("notes", "create", { folder: place, text: now, id });
      const early = !path && n.text !== now;  // the first try did arrive, with less text
      path = n.path; writer ??= new Writer("notes", path, n.hash); sent = early ? n.text : now; failed = false;
      if (text === sent) clean(); else { forget("quick:" + id); keep("notes:" + path, { text, hash: writer.hash }); }
      if (early) schedule();
      remember("quickPlace", place);
    } catch (e: any) {
      failed = true;
      if (e?.code !== "network") show(errorText(e), "error");
    } finally {
      busy = false;
    }
  }

  async function close() {
    if (closing) return;
    closing = true;
    clearTimeout(timer);
    let over = false;
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
    await Promise.race([wait(4000), (async () => {  // a server that does not answer does not hold the popup
      while (busy && !over) await wait(50);
      for (let n = 0; n < 2 && !over && text !== sent && !(n && failed); n++) await save();
    })()]);
    over = true;
    if (text !== sent && text.trim()) {  // it waits in this browser and is sent when the server answers
      let here: boolean;
      if (path) here = keep("notes:" + path, { text, hash: writer!.hash });
      else {
        capture({ id, kind: "note", text, note: "", target: place, ...(tried.length ? { sent: tried } : {}) }).then((r) => { if (r.refused) show(errorText({ code: r.refused }), "error"); }, () => {});
        here = pending().some((x) => x.id === id);
        if (here) forget("quick:" + id);
      }
      if (!here) { closing = false; show(t("drafts.noRoom"), "error"); return false; }
      show(t("drafts.kept"));
      onClose("");
      return;
    }
    if (path && !text.trim()) {  // emptied again: the made note goes away (to the trash, K17)
      api.act("notes", "trash", { path }).catch(() => {});  // left as an empty note
      clean();
      path = "";
    }
    if (!text.trim()) clean();
    onClose(path);
  }
  backCloses(() => true, close);

  function keys(e: KeyboardEvent) {
    if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); close(); }
    else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); close(); }
  }
  onMount(() => {
    const before = document.activeElement as HTMLElement | null;
    document.body.classList.add("modalOpen");
    return () => { clearTimeout(timer); document.body.classList.remove("modalOpen"); before?.focus?.(); };
  });
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="backdrop" onpointerdown={(e) => { if (e.target === e.currentTarget) close(); }} onkeydown={keys}>
  <div class="sheet" role="dialog" aria-modal="true" aria-label={t("notes.new")} bind:this={dialog}>
    <div class="topRow">
      <label class="place">
        <span class="sr">{t("notes.place")}</span>
        <select bind:value={place} disabled={!!path} aria-label={t("notes.place")}>
          {#each options as p}<option value={p.value}>{p.label}</option>{/each}
        </select>
      </label>
      <span class="state small muted" class:warn={failed} aria-live="polite">{status}</span>
      <span class="grow"></span>
      <button class="btn small" onclick={close}>{t("notes.done")}</button>
    </div>
    <div class="body">
      <NoteEditor value={text} onChange={(v) => (text = v)} onSave={save} focus={true} placeholder={t("notes.writeHere")} compact={true} onSubmit={close}
        picturesPrivate={(path || place).toLowerCase().split("/").includes("private")} onLate={latePicture} />
    </div>
    <p class="hint small muted">{t("notes.quickHint")}</p>
  </div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; z-index: 60; background: rgba(8, 6, 20, 0.45); display: grid; grid-template-columns: minmax(0, 1fr); place-items: start center;
    padding: clamp(0.5rem, 8vh, 6rem) 1rem 1rem; overflow-y: auto; }
  .sheet { width: min(680px, 100%); background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: var(--cornerXL);
    box-shadow: 0 24px 60px var(--c-shadow); padding: 0.8rem 1rem 0.6rem; display: flex; flex-direction: column; gap: 0.4rem;
    max-height: calc(100dvh - 2rem); min-height: min(22rem, calc(100dvh - 2rem)); }
  .topRow, .hint { flex-shrink: 0; }
  .sheet, .body, .topRow { min-width: 0; }  /* the editor's toolbar scrolls inside; it never widens the popup */
  .topRow { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }
  .place select { width: auto; max-width: 14rem; padding: 0.3rem 0.6rem; border-radius: var(--cornerRound); font-size: 0.85rem; background: var(--c-bg); }
  .state.warn { color: var(--c-danger); }
  .body { flex: 1; min-height: 10rem; overflow: auto; display: flex; flex-direction: column; }
  .hint { margin: 0; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  @media (max-width: 640px) {
    .backdrop { padding: 0; place-items: stretch; }
    .sheet { width: 100%; max-height: none; min-height: 100dvh; border-radius: 0; border: none;
      padding: calc(0.6rem + env(safe-area-inset-top)) 0.8rem calc(0.6rem + env(safe-area-inset-bottom)); }
    .hint { display: none; }
  }
</style>
