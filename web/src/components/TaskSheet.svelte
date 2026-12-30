<script lang="ts" module>
  // every, remind: of a repeat (kind "repeat"), and the notice before it; remind also of a plan item.
  export type Draft = { kind: "item" | "task" | "repeat"; title: string; notes: string; date: string; status: string; project: string;
    doneWhen: string; proof: string; was?: string; every?: string; remind?: number | null };  // was: the task's status on disk (a drag to Done opens as done)
</script>

<script lang="ts">
  // Edit one task: a wide panel on the right (PC) or a full page (phone). A plan item (a `- [ ]` line of a day) has
  // title, notes (the lines under it), day and done; "Make it a task" turns it into a task note (kind: task).
  // A task note has title, notes (its `## Notes`), due date, status, project and done-when (done then needs a proof).
  import { onMount, tick, untrack } from "svelte";
  import { t } from "../lib/i18n";
  import { backCloses } from "../lib/nav.svelte";
  import { allKept, keep, adopt, forget, merge } from "../lib/drafts";
  import { show } from "../lib/toast.svelte";
  import { EVERY, REMIND } from "../lib/repeats";

  let { name, start, projects, today, readOnly: closedNow = false, onSave, onDelete, onClose, openNote = null, canRemind = false, onSkip = null }: {
    name: string; start: Draft; projects: string[]; today: string; readOnly?: boolean;
    onSave: (d: Draft) => Promise<boolean>; onDelete: () => void; onClose: () => void; openNote?: (() => void) | null; canRemind?: boolean; onSkip?: (() => void) | null;
  } = $props();

  const BOARD = ["inbox", "active", "waiting", "blocked"];
  // The panel edits its own copy, kept in this browser until it is saved: a closed tab loses nothing.
  const FORM = () => "form:" + name;
  // svelte-ignore state_referenced_locally
  let from: Draft = { ...start };  // what d was typed on; the file may change meanwhile
  function onNow(was: Draft, mine: Draft): Draft {
    const m = merge(was, mine, { ...start });
    from = { ...start };
    if (m.both) show(t("taskSheet.both"), "error");
    return m.form;
  }
  // Opened to read only (kept on this device, no connection): it stays so until it is closed. A text of it not sent yet is
  // neither taken nor touched here: this panel could not save it, and closing would delete it.
  // svelte-ignore state_referenced_locally
  const toRead = closedNow;
  let readOnly = $derived(toRead || closedNow);
  // svelte-ignore state_referenced_locally
  const waits = toRead && allKept(FORM()).some((e) => e.name === FORM());
  function first(): Draft {
    if (toRead) return { ...start };
    const d = adopt(FORM());
    try { if (d?.hash) return onNow(JSON.parse(d.hash), JSON.parse(d.text)); } catch { /* old value */ }
    return { ...start };
  }
  let d = $state<Draft>(first());
  $effect(() => { const now = JSON.stringify(start); untrack(() => { if (now !== JSON.stringify(from)) d = onNow(from, { ...d }); }); });
  let sending = $state(false);
  let titleBox: HTMLTextAreaElement | undefined = $state();
  let sheet: HTMLDivElement | undefined = $state();
  let proofBox: HTMLInputElement | undefined = $state();
  let dirty = $derived(JSON.stringify(d) !== JSON.stringify(start));
  $effect(() => { if (toRead) return; if (dirty) keep(FORM(), { text: JSON.stringify(d), hash: JSON.stringify(start) }); else forget(FORM()); });
  let becomesTask = $derived(start.kind === "item" && d.kind === "task");
  function makeTask(on: boolean) {
    Object.assign(d, on ? { kind: "task", status: "inbox" } : { kind: "item", status: start.status, project: "", doneWhen: "", date: d.date || start.date });
  }
  let needsProof = $derived(d.status === "done" && !!d.doneWhen.trim() && d.kind === "task"
    && (start.was ?? start.status) !== "done");

  function shift(day: string, n: number): string {
    const x = new Date((day || today) + "T00:00:00Z");
    x.setUTCDate(x.getUTCDate() + n);
    return x.toISOString().slice(0, 10);
  }
  function grow(el: HTMLTextAreaElement) {  // the box is as tall as its text
    const fit = () => { el.style.height = "auto"; el.style.height = el.scrollHeight + 2 + "px"; };
    fit();
    el.addEventListener("input", fit);
    return { destroy: () => el.removeEventListener("input", fit) };
  }

  async function save(e?: Event) {
    e?.preventDefault();
    if (sending || readOnly || !d.title.trim()) return;
    if (needsProof && !d.proof.trim()) { proofBox?.focus(); return; }
    sending = true;
    const form = FORM();
    try {  // the panel closes when it is saved; refused or no answer: the text stays here
      if (await onSave({ ...d, title: d.title.replace(/\s+/g, " ").trim() })) { forget(form); if (here) onClose(); }
    } finally { sending = false; }
  }
  function close() {
    if (toRead) { onClose(); return true; }
    if (dirty && !confirm(t("taskSheet.discard"))) return false;
    forget(FORM());
    onClose();
  }
  backCloses(() => true, close);
  function keys(e: KeyboardEvent) {  // on the window: works wherever the focus is; Tab stays inside the panel
    if (e.key === "Escape") { e.preventDefault(); close(); }
    else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save(e);
    else if (e.key === "Tab" && sheet) {
      const all = [...sheet.querySelectorAll<HTMLElement>("button, input, select, textarea, [tabindex]:not([tabindex='-1'])")]
        .filter((x) => !x.hasAttribute("disabled") && x.offsetParent !== null);
      if (!all.length) return;
      const at = all.indexOf(document.activeElement as HTMLElement);
      if (e.shiftKey && at <= 0) { e.preventDefault(); all[all.length - 1].focus(); }
      else if (!e.shiftKey && (at === -1 || at === all.length - 1)) { e.preventDefault(); all[0].focus(); }
    }
  }
  function titleKeys(e: KeyboardEvent) {  // the title is one line: Enter saves
    if (e.key === "Enter" && !e.shiftKey) save(e);
  }

  let here = true;  // closed while it was sending: another one may be open now
  onMount(() => {
    const before = document.activeElement as HTMLElement | null;
    document.body.classList.add("modalOpen");
    tick().then(() => {
      if (needsProof) proofBox?.focus();
      else { titleBox?.focus(); titleBox?.setSelectionRange(titleBox.value.length, titleBox.value.length); }
    });
    return () => { here = false; document.body.classList.remove("modalOpen"); if (before?.isConnected) before.focus(); };
  });
</script>

<svelte:window onkeydown={keys} />
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="backdrop" onpointerdown={(e) => { if (e.target === e.currentTarget) close(); }}>
  <div class="sheet" bind:this={sheet} role="dialog" aria-modal="true" aria-label={t("taskSheet.title")}><form class="sheetForm" onsubmit={save}>
    <header class="top">
      <button type="button" class="iconBtn" onclick={close} aria-label={t("close")}>
        <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
      </button>
      <span class="kind small muted">{t(start.kind === "task" ? "taskSheet.taskNote" : start.kind === "repeat" ? "plans.repeat" : "taskSheet.planItem")}</span>
      <span class="grow"></span>
      {#if !readOnly}<button class="btn" type="submit" disabled={sending || !d.title.trim()}>{sending ? t("notes.saving") : t("save")}</button>{/if}
    </header>

    <div class="body">
      {#if waits}<div class="hint small">{t("offline.draft")}</div>{/if}
      <label class="field">
        <span class="lbl">{t("board.titleLabel")}</span>
      <textarea class="titleBox" rows="1" maxlength="500" bind:value={d.title} bind:this={titleBox} use:grow onkeydown={titleKeys}
        placeholder={t("taskSheet.titleHint")} readonly={readOnly}></textarea>
      </label>

      {#if d.kind !== "repeat"}<label class="field">
        <span class="lbl">{t("taskSheet.notes")}</span>
        <textarea class="notes" rows="4" maxlength="4000" bind:value={d.notes} use:grow placeholder={t("taskSheet.notesHint")} readonly={readOnly}></textarea>
      </label>{/if}

      <fieldset class="grid2" disabled={readOnly}>
        <div class="field">
          <span class="lbl" id="dateLbl">{t(d.kind === "item" ? "taskSheet.day" : d.kind === "repeat" ? "plans.firstDay" : "board.due")}</span>
          <div class="dateRow">
            <button type="button" class="btn ghost small" onclick={() => (d.date = shift(d.date, -1))} aria-label={t("tasks.dayBefore")}>&#8592;</button>
            <label class="dateShown"><span>{d.date || t("taskSheet.noDate")}</span>
              <input type="date" bind:value={d.date} aria-labelledby="dateLbl" required={d.kind !== "task"} /></label>
            <button type="button" class="btn ghost small" onclick={() => (d.date = shift(d.date, 1))} aria-label={t("tasks.dayAfter")}>&#8594;</button>
          </div>
          <div class="chips">
            <button type="button" class="chip" class:on={d.date === today} onclick={() => (d.date = today)}>{t("tasks.today")}</button>
            <button type="button" class="chip" class:on={d.date === shift(today, 1)} onclick={() => (d.date = shift(today, 1))}>{t("tasks.tomorrow")}</button>
            {#if d.kind === "task"}<button type="button" class="chip" class:on={!d.date} onclick={() => (d.date = "")}>{t("taskSheet.noDate")}</button>{/if}
          </div>
        </div>
        {#if d.kind === "repeat"}
          <label class="field">
            <span class="lbl">{t("plans.repeat")}</span>
            <select bind:value={d.every}>{#each EVERY as e}<option value={e}>{t("plans." + e)}</option>{/each}</select>
          </label>
        {/if}
        {#if d.kind !== "task" && (canRemind || typeof d.remind === "number")}
          <label class="field">
            <span class="lbl">{t("plans.remind")}</span>
            <select bind:value={d.remind}>
              <option value={null}>{t("plans.remind.no")}</option>
              {#each [...new Set([...REMIND, ...(typeof start.remind === "number" ? [start.remind] : [])])].sort((a, b) => a - b) as n}<option value={n}>{n < 2 ? t("plans.remind." + n) : t("plans.remind.n", { n })}</option>{/each}
            </select>
          </label>
        {/if}
        {#if d.kind !== "repeat"}<label class="field">
          <span class="lbl">{t("board.status")}</span>
          <select bind:value={d.status}>
            {#if d.kind === "item"}
              <option value="open">{t("taskSheet.open")}</option>
              <option value="done">{t("board.done")}</option>
            {:else}
              {#each becomesTask ? BOARD : [...BOARD, "done", "cancelled"] as s}<option value={s}>{t("board." + s)}</option>{/each}
            {/if}
          </select>
        </label>{/if}
        {#if d.kind === "task"}
          <label class="field">
            <span class="lbl">{t("board.project")}</span>
            <select bind:value={d.project}>
              <option value="">{t("board.noProject")}</option>
              {#each projects as pr}<option value={pr}>{pr}</option>{/each}
            </select>
          </label>
          <label class="field">
            <span class="lbl">{t("board.doneWhenShort")}</span>
            <input type="text" maxlength="300" bind:value={d.doneWhen} placeholder={t("board.doneWhen")} />
          </label>
        {/if}
      </fieldset>

      {#if needsProof}
        <label class="field proof">
          <span class="lbl">{t("taskSheet.proof", { when: d.doneWhen })}</span>
          <input type="text" maxlength="300" bind:value={d.proof} bind:this={proofBox} required />
        </label>
      {/if}
      {#if becomesTask}
        <div class="hint small"><span>{t("taskSheet.becomesTask")}</span> <button type="button" class="btn ghost small" onclick={() => makeTask(false)}>{t("taskSheet.stayItem")}</button></div>
      {/if}

      <div class="foot">
        {#if d.kind === "item" && !readOnly}<button type="button" class="btn small" onclick={() => makeTask(true)}>{t("taskSheet.makeTask")}</button>{/if}
        {#if openNote}<button type="button" class="btn ghost small" onclick={openNote}>{t("taskSheet.openNote")}</button>{/if}
        <span class="grow"></span>
        {#if !readOnly && onSkip}<button type="button" class="btn ghost small" onclick={onSkip}>{t("plans.skip")}</button>{/if}
        {#if !readOnly}<button type="button" class="btn danger small" onclick={onDelete}>{t(start.kind === "repeat" ? "plans.deleteAll" : "tasks.delete")}</button>{/if}
      </div>
      <p class="keys small muted">{t("taskSheet.keys")}</p>
    </div>
  </form></div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; z-index: 60; background: rgba(8, 6, 20, 0.4); display: flex; justify-content: flex-end; }
  .sheet { width: min(36rem, 100%); height: 100%; background: var(--c-bg); border-left: 1px solid var(--c-border);
    box-shadow: -12px 0 40px var(--c-shadow); display: flex; flex-direction: column; animation: slide 0.16s ease-out; }
  @keyframes slide { from { transform: translateX(2rem); opacity: 0.4; } }
  .sheetForm { display: contents; }
  .top { display: flex; align-items: center; gap: 0.5rem; padding: calc(0.6rem + env(safe-area-inset-top)) 1rem 0.6rem;
    border-bottom: 1px solid var(--c-divider); flex-shrink: 0; }
  .kind { text-transform: uppercase; letter-spacing: 0.06em; font-size: 0.72rem; }
  .body { flex: 1; overflow-y: auto; padding: 1rem 1.2rem calc(1.5rem + env(safe-area-inset-bottom)); display: grid; gap: 1rem; align-content: start; }
  .titleBox { font-size: 1.08rem; font-weight: 600; resize: none; min-height: 0; overflow: hidden; line-height: 1.4; }
  .field { display: grid; gap: 0.3rem; min-width: 0; align-content: start; }
  .lbl { font-size: 0.78rem; font-weight: 600; color: var(--c-textMuted); }
  .notes { min-height: 6rem; resize: none; overflow: hidden; line-height: 1.55; }
  .grid2 { border: 0; margin: 0; padding: 0; min-width: 0; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(13rem, 100%), 1fr)); gap: 0.9rem; }
  .dateRow { display: flex; gap: 0.3rem; align-items: center; }
  /* the date shows as YYYY-MM-DD; the browser's own picker lies invisibly over it */
  .dateShown { position: relative; flex: 1; min-width: 0; display: flex; align-items: center; padding: 0.55rem 0.8rem; border-radius: var(--corner);
    border: 1px solid var(--c-border); font-variant-numeric: tabular-nums; cursor: pointer; }
  .dateShown:focus-within { border-color: var(--c-primary); box-shadow: 0 0 0 3px var(--c-primarySoft); }
  .dateShown input { position: absolute; inset: 0; opacity: 0; width: 100%; padding: 0; cursor: pointer; color-scheme: dark light; }
  .dateShown input::-webkit-calendar-picker-indicator { position: absolute; inset: 0; width: 100%; height: 100%; cursor: pointer; }
  .chips { display: flex; gap: 0.35rem; flex-wrap: wrap; }
  .chip { border: 1px solid var(--c-border); background: none; color: var(--c-textMuted); border-radius: var(--cornerRound); padding: 0.15rem 0.7rem;
    font: inherit; font-size: 0.8rem; cursor: pointer; }
  .chip.on { border-color: var(--c-primary); color: var(--c-primary); background: var(--c-primarySoft); }
  .proof .lbl { white-space: pre-line; color: var(--c-text); }
  .hint { display: flex; flex-wrap: wrap; gap: 0.5rem; align-items: center; margin: 0; padding: 0.6rem 0.8rem; border-radius: var(--corner); background: var(--c-primarySoft); color: var(--c-text); }
  .foot { display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap; padding-top: 0.4rem; border-top: 1px solid var(--c-divider); }
  .keys { margin: 0; }
  @media (max-width: 640px) {
    .backdrop { background: var(--c-bg); }
    .sheet { width: 100%; border: none; box-shadow: none; animation: none; }
    .keys { display: none; }
  }
</style>
