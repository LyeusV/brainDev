<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText, lang } from "../lib/i18n";
  import { nav } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import { tick } from "svelte";
  const p = panel("tasks");
  let text = $state("");
  let when = $state("");       // YYYY-MM-DD; empty until the page knows today
  let doneWhen = $state("");
  let details = $state(false);
  let readOnly = $derived(!!nav.status?.readOnly);
  let today = $derived(p.data?.today ?? "");
  $effect(() => { if (today && !when) when = today; });

  // Dates as plain YYYY-MM-DD; the math runs in UTC so no time zone can shift a day.
  function shift(d: string, n: number): string {
    const x = new Date(d + "T00:00:00Z");
    x.setUTCDate(x.getUTCDate() + n);
    return x.toISOString().slice(0, 10);
  }
  function dayName(d: string): string {
    if (!today || !d) return "";
    if (d === today) return t("tasks.today");
    if (d === shift(today, 1)) return t("tasks.tomorrow");
    if (d === shift(today, -1)) return t("tasks.yesterday");
    return new Date(d + "T00:00:00Z").toLocaleDateString(lang(), { weekday: "long", timeZone: "UTC" });
  }

  // Every change shows at once; the server's answer replaces the list, a refusal puts the old list back.
  async function send(action: string, body: any, undo: (() => void) | null = null) {
    try {
      const out = await api.act("tasks", action, body);
      p.data = out;
      return out;
    } catch (err) {
      undo?.();
      show(errorText(err), "error");
      p.reload();
      return null;
    }
  }

  async function add(e: Event) {
    e.preventDefault();
    if (!text.trim() || !when) return;
    const entry = text.trim(), day = when;
    const card = p.data?.days.find((d: any) => d.day === day);
    if (card && !(details && doneWhen.trim())) card.items.push({ line: -1, text: entry, done: false, pending: true });
    text = "";
    const out = await send("add", { text: entry, day, doneWhen: details ? doneWhen.trim() : "" });
    if (out) { show(t("tasks.added", { day: `${dayName(day)} · ${day}` }), "ok"); doneWhen = ""; }
  }
  function keys(e: KeyboardEvent) {  // Alt + up/down: day before/after, without leaving the text
    if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); when = shift(when, e.key === "ArrowUp" ? 1 : -1); }
  }

  // --- plan items ---
  let editing = $state("");     // "day/line" of the item being edited
  let draft = $state({ text: "", day: "" });
  const key = (day: string, i: any) => `${day}/${i.line}`;
  async function startEdit(day: string, i: any) {
    if (readOnly || i.pending) return;
    editing = key(day, i);
    draft = { text: i.text, day };
    await tick();
    (document.getElementById("edit-" + editing) as HTMLInputElement | null)?.select();
  }
  async function saveEdit(day: any, i: any) {
    const newText = draft.text.trim(), newDay = draft.day;
    editing = "";
    if (!newText || (newText === i.text && newDay === day.day)) return;
    const old = i.text;
    i.text = newText;
    if (newDay !== day.day) day.items = day.items.filter((x: any) => x !== i);
    const out = await send("editItem", { day: day.day, line: i.line, text: old, newText, newDay: newDay !== day.day ? newDay : "" }, () => { i.text = old; });
    if (out && newDay !== day.day) show(t("tasks.moved", { day: `${dayName(newDay)} · ${newDay}` }), "ok");
  }
  function editKeys(e: KeyboardEvent, day: any, i: any) {
    if (e.key === "Enter") { e.preventDefault(); saveEdit(day, i); }
    else if (e.key === "Escape") { e.preventDefault(); editing = ""; }
    else if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); draft.day = shift(draft.day, e.key === "ArrowUp" ? 1 : -1); }
  }
  async function toggle(day: string, i: any, done: boolean) {
    i.done = done;
    await send("setDone", { day, line: i.line, text: i.text, done }, () => { i.done = !done; });
  }
  async function remove(day: any, i: any) {
    day.items = day.items.filter((x: any) => x !== i);
    const out = await send("deleteItem", { day: day.day, line: i.line, text: i.text });
    if (out?.removed) show(t("tasks.deleted"), "info", { label: t("undo"), run: () => send("restoreItem", out.removed) });
  }

  // --- board ---
  let dragging: any = $state(null);
  let over = $state("");
  let editTask = $state("");    // path of the task being edited
  let form = $state({ title: "", due: "", status: "", project: "", doneWhen: "" });
  async function moveTo(task: any, status: string) {
    if (!task || task.status === status) return;
    let proof = "";
    if (status === "done" && task.doneWhen) {
      proof = prompt(t("board.proof", { when: task.doneWhen })) ?? "";
      if (!proof.trim()) return;
    }
    const old = task.status;
    task.status = status;
    await send("moveTask", { path: task.path, status, hash: task.hash, proof }, () => { task.status = old; });
  }
  function column(status: string) { return (p.data?.board?.tasks ?? []).filter((x: any) => x.status === status); }
  function openTask(task: any) {
    editTask = task.path;
    form = { title: task.title, due: task.due || "", status: task.status, project: task.project || "", doneWhen: task.doneWhen || "" };
  }
  async function saveTask(e: Event, task: any) {
    e.preventDefault();
    const body: any = { path: task.path, hash: task.hash };
    for (const k of ["title", "due", "status", "project", "doneWhen"] as const) {
      if ((form[k] ?? "") !== (task[k] ?? "")) body[k] = form[k];
    }
    if (body.status === "done" && (form.doneWhen || task.doneWhen)) {
      body.proof = prompt(t("board.proof", { when: form.doneWhen || task.doneWhen })) ?? "";
      if (!body.proof.trim()) return;
    }
    editTask = "";
    if (Object.keys(body).length === 2) return;
    const before = { ...task };
    Object.assign(task, { title: form.title, due: form.due, status: form.status, project: form.project, doneWhen: form.doneWhen });
    const out = await send("editTask", body, () => Object.assign(task, before));
    if (out) show(t("board.saved"), "ok");
  }
  async function trashTask(task: any) {
    editTask = "";
    if (p.data) p.data.board.tasks = p.data.board.tasks.filter((x: any) => x !== task);
    const out = await send("trashTask", { path: task.path, hash: task.hash });
    if (out?.trashed) show(t("board.trashed"), "info", { label: t("undo"), run: async () => {
      try { await api.act("trash", "restore", { id: out.trashed }); } catch (err) { show(errorText(err), "error"); }
      p.reload();
    } });
  }
</script>

<Head title={t("panel.tasks")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  <p class="muted">{t("tasks.open", { n: p.data.openCount })}</p>
  {#if !readOnly}
    <form class="card entry" onsubmit={add}>
      <input class="what" type="text" maxlength="500" placeholder={t("tasks.placeholder")} bind:value={text} onkeydown={keys} aria-label={t("tasks.placeholder")} />
      <div class="row wrap when">
        <button class="btn ghost small" type="button" onclick={() => (when = shift(when, -1))} aria-label={t("tasks.dayBefore")} title={t("tasks.dayBefore")}>&#8592;</button>
        <input type="date" bind:value={when} required aria-label={t("board.due")} />
        <button class="btn ghost small" type="button" onclick={() => (when = shift(when, 1))} aria-label={t("tasks.dayAfter")} title={t("tasks.dayAfter")}>&#8594;</button>
        <span class="dayName" class:other={when !== today}>{dayName(when)}</span>
        {#if when !== today}<button class="btn ghost small" type="button" onclick={() => (when = today)}>{t("tasks.today")}</button>{/if}
        <span class="grow"></span>
        <button class="btn ghost small" type="button" aria-pressed={details} onclick={() => (details = !details)}>{t("tasks.details")}</button>
        <button class="btn" type="submit" disabled={!text.trim()}>{t("tasks.add")}</button>
      </div>
      {#if details}
        <input type="text" maxlength="300" placeholder={t("board.doneWhen")} bind:value={doneWhen} aria-label={t("board.doneWhen")} />
        <p class="small muted hint">{t("tasks.detailsHint")}</p>
      {/if}
    </form>
  {/if}
  {#snippet dayCard(day: any)}
    <section class="card">
      <h2>{dayName(day.day)} · {day.day} {#if day.items.length}<span class="muted small">{day.items.filter((i: any) => i.done).length}/{day.items.length}</span>{/if}</h2>
      {#if day.items.length}
        <ul class="list items">
          {#each day.items as i}
            <li class="item" class:pending={i.pending}>
              {#if editing === key(day.day, i)}
                <div class="row wrap editRow">
                  <input id={"edit-" + key(day.day, i)} class="grow" type="text" maxlength="500" bind:value={draft.text}
                    onkeydown={(e) => editKeys(e, day, i)} aria-label={t("tasks.edit")} />
                  <input type="date" bind:value={draft.day} aria-label={t("tasks.moveDay")} title={t("tasks.moveDay")} />
                  <button class="btn small" onclick={() => saveEdit(day, i)}>{t("save")}</button>
                  <button class="btn ghost small" onclick={() => (editing = "")}>{t("cancel")}</button>
                </div>
              {:else}
                <input type="checkbox" checked={i.done} disabled={readOnly || i.pending} aria-label={i.text}
                  onchange={(e) => toggle(day.day, i, (e.target as HTMLInputElement).checked)} />
                <button class="itemText grow" class:done={i.done} disabled={readOnly} title={t("tasks.edit")} onclick={() => startEdit(day.day, i)}>{i.text}</button>
                {#if !readOnly && !i.pending}
                  <span class="tools">
                    <button class="iconBtn small" title={t("tasks.edit")} aria-label={t("tasks.edit")} onclick={() => startEdit(day.day, i)}>
                      <svg viewBox="0 0 24 24" width="16" height="16"><path d="M4 20h4L19 9l-4-4L4 16zM14 6l4 4" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg></button>
                    <button class="iconBtn small" title={t("tasks.delete")} aria-label={t("tasks.delete")} onclick={() => remove(day, i)}>
                      <svg viewBox="0 0 24 24" width="16" height="16"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg></button>
                  </span>
                {/if}
              {/if}
            </li>
          {/each}
        </ul>
      {:else}<p class="muted">{t("tasks.none")}</p>{/if}
      <NoteLink path={day.path} />
    </section>
  {/snippet}
  {@const shown = p.data.days.filter((d: any) => d.today || d.later || d.open)}
  {@const settled = p.data.days.filter((d: any) => !d.today && !d.later && !d.open)}
  {#each shown as day (day.day)}{@render dayCard(day)}{/each}
  {#if settled.length}
    <details class="card settled">
      <summary>{t("tasks.settled", { n: settled.length })}</summary>
      {#each settled as day (day.day)}{@render dayCard(day)}{/each}
    </details>
  {/if}
  <section class="card">
    <h2>{t("board.title")}</h2>
    <div class="board">
      {#each p.data.board?.statuses ?? [] as status}
        <div class="col" class:over={over === status} role="list" aria-label={t("board." + status)}
          ondragover={(e) => { if (!readOnly) { e.preventDefault(); over = status; } }}
          ondragleave={() => { if (over === status) over = ""; }}
          ondrop={(e) => { e.preventDefault(); over = ""; moveTo(dragging, status); dragging = null; }}>
          <h3>{t("board." + status)} <span class="muted">{column(status).length}</span></h3>
          {#each column(status) as task (task.path)}
            <div class="task" role="listitem" draggable={!readOnly && editTask !== task.path} ondragstart={() => (dragging = task)}>
              {#if editTask === task.path}
                <!-- svelte-ignore a11y_no_noninteractive_element_interactions (Esc closes the form from any field) -->
                <form class="taskForm" onsubmit={(e) => saveTask(e, task)} onkeydown={(e) => { if (e.key === "Escape") editTask = ""; }}>
                  <input type="text" maxlength="500" bind:value={form.title} aria-label={t("board.titleLabel")} required />
                  <label class="small muted">{t("board.due")}<input type="date" bind:value={form.due} /></label>
                  <label class="small muted">{t("board.status")}
                    <select bind:value={form.status}>{#each ["inbox", "active", "waiting", "blocked", "done", "cancelled"] as s}<option value={s}>{t("board." + s)}</option>{/each}</select></label>
                  <label class="small muted">{t("board.project")}
                    <select bind:value={form.project}><option value="">{t("board.noProject")}</option>{#each p.data.board.projects ?? [] as pr}<option value={pr}>{pr}</option>{/each}</select></label>
                  <input type="text" maxlength="300" bind:value={form.doneWhen} placeholder={t("board.doneWhen")} aria-label={t("board.doneWhen")} />
                  <div class="row wrap">
                    <button class="btn small" type="submit">{t("save")}</button>
                    <button class="btn ghost small" type="button" onclick={() => (editTask = "")}>{t("cancel")}</button>
                    <span class="grow"></span>
                    <button class="btn danger small" type="button" onclick={() => trashTask(task)}>{t("tasks.delete")}</button>
                  </div>
                </form>
              {:else}
                <div class="row top">
                  <div class="title grow"><NoteLink path={task.path} label={task.title} /></div>
                  {#if !readOnly}
                    <button class="iconBtn small" title={t("board.edit")} aria-label={t("board.edit")} onclick={() => openTask(task)}>
                      <svg viewBox="0 0 24 24" width="15" height="15"><path d="M4 20h4L19 9l-4-4L4 16zM14 6l4 4" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg></button>
                  {/if}
                </div>
                <div class="small muted">
                  {#if task.due}<span class="tag" class:error={task.late === "late"} class:warn={task.late === "today"}>{task.due}</span>{/if}
                  {#if task.project}<span class="tag">{task.project}</span>{/if}
                </div>
                {#if task.doneWhen}<div class="small muted">{t("board.doneWhenShort")}: {task.doneWhen}</div>{/if}
                {#if !readOnly}
                  <select aria-label={t("board.move")} value={task.status} onchange={(e) => moveTo(task, (e.target as HTMLSelectElement).value)}>
                    {#each p.data.board.statuses as s}<option value={s}>{t("board." + s)}</option>{/each}
                  </select>
                {/if}
              {/if}
            </div>
          {/each}
        </div>
      {/each}
    </div>
  </section>
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  .entry { display: grid; gap: 0.6rem; }
  .entry .what { font-size: 1rem; }
  .when { gap: 0.4rem; align-items: center; }
  .when input[type="date"], .editRow input[type="date"], .taskForm input[type="date"] { width: 10rem; background: var(--c-bg); color: var(--c-text); color-scheme: dark light; }
  .dayName { font-size: 0.9rem; color: var(--c-textMuted); min-width: 5rem; }
  .dayName.other { color: var(--c-primary); font-weight: 600; }
  .hint { margin: 0; }
  .settled { padding: 0.8rem 1rem; }
  .settled summary { cursor: pointer; color: var(--c-textMuted); }
  .settled > :global(section) { margin: 0.7rem 0 0; box-shadow: none; }
  .item { display: flex; align-items: center; gap: 0.55rem; min-height: 2.2rem; }
  .item.pending { opacity: 0.6; }
  .itemText { background: none; border: none; padding: 0.2rem 0; color: var(--c-text); font: inherit; text-align: left; cursor: text; }
  .itemText.done { text-decoration: line-through; color: var(--c-textMuted); }
  .itemText:disabled { cursor: default; }
  .tools { display: flex; gap: 0.15rem; opacity: 0; transition: opacity 0.12s; }
  .item:hover .tools, .item:focus-within .tools { opacity: 1; }
  .iconBtn.small { padding: 0.25rem; }
  .editRow { width: 100%; gap: 0.4rem; }
  .board { display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr)); gap: 0.7rem; margin-top: 0.8rem; }
  .col { background: var(--c-bg); border: 1px solid var(--c-border); border-radius: 12px; padding: 0.6rem; min-height: 5rem; }
  .col.over { border-color: var(--c-primary); box-shadow: 0 0 0 3px var(--c-primarySoft); }
  .col h3 { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.06em; margin: 0 0 0.5rem; }
  .task { background: var(--c-bgAlt); border: 1px solid var(--c-divider); border-radius: 10px; padding: 0.5rem 0.6rem; margin-bottom: 0.5rem; cursor: grab; }
  .task .title :global(a) { font-family: inherit; font-size: 0.92rem; color: var(--c-text); }
  .task select { margin-top: 0.4rem; padding: 0.25rem 0.4rem; font-size: 0.8rem; }
  .taskForm { display: grid; gap: 0.45rem; cursor: default; }
  .taskForm label { display: grid; gap: 0.2rem; }
  .taskForm input[type="date"] { width: 100%; }
  @media (hover: none) { .tools { opacity: 1; } }
</style>
