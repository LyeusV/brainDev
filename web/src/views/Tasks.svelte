<script lang="ts">
  // Tasks: a quick add line on top (Enter adds to the chosen day), the days' plan items (plans/plan-<day>.md) and the
  // task notes (board, by status). A click on a task opens it in TaskSheet: a wide panel (PC) or a full page (phone).
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText, lang } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import TaskSheet, { type Draft } from "../components/TaskSheet.svelte";

  const p = panel("tasks");
  let text = $state("");
  let when = $state("");
  let readOnly = $derived(!!nav.status?.readOnly);
  let today = $derived(p.data?.today ?? "");
  $effect(() => { if (today && !when) when = today; });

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

  // Every change shows at once; the server's answer replaces the data, a refusal reloads it.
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
    if (card) card.items.push({ line: -1, text: entry, done: false, notes: "", pending: true });
    text = "";
    const out = await send("add", { text: entry, day });
    if (out && day !== today) show(t("tasks.added", { day: `${dayName(day)} · ${day}` }), "ok");
  }
  function addKeys(e: KeyboardEvent) {  // Alt + up/down: day after/before without leaving the text
    if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); when = shift(when, e.key === "ArrowUp" ? 1 : -1); }
  }

  // --- plan items ---
  async function toggle(day: string, i: any, done: boolean) {
    i.done = done;
    await send("setDone", { day, line: i.line, text: i.text, done }, () => { i.done = !done; });
  }
  async function removeItem(day: any, i: any) {
    day.items = day.items.filter((x: any) => x !== i);
    const out = await send("deleteItem", { day: day.day, line: i.line, text: i.text });
    if (out?.removed) show(t("tasks.deleted"), "info", { label: t("undo"), run: () => send("restoreItem", out.removed) });
  }

  // --- task notes ---
  let dragging: any = $state(null);
  let over = $state("");
  function column(status: string) { return (p.data?.board?.tasks ?? []).filter((x: any) => x.status === status); }
  async function moveTo(task: any, status: string) {
    if (!task || task.status === status) return;
    if (status === "done" && task.doneWhen) { openTask(task, "done"); return; }  // the proof is asked in the panel
    const old = task.status;
    task.status = status;
    await send("moveTask", { path: task.path, status, hash: task.hash }, () => { task.status = old; });
  }
  async function trashTask(task: any) {
    if (p.data) p.data.board.tasks = p.data.board.tasks.filter((x: any) => x !== task);
    const out = await send("trashTask", { path: task.path, hash: task.hash });
    if (out?.trashed) show(t("board.trashed"), "info", { label: t("undo"), run: async () => {
      try { await api.act("trash", "restore", { id: out.trashed }); } catch (err) { show(errorText(err), "error"); }
      p.reload();
    } });
  }

  // --- the panel ---
  type Open = { start: Draft; day?: any; item?: any; task?: any };
  let sheet = $state<Open | null>(null);
  function openItem(day: any, i: any) {
    if (i.pending) return;
    sheet = { day, item: i, start: { kind: "item", title: i.text, notes: i.notes ?? "", date: day.day, status: i.done ? "done" : "open",
      project: "", doneWhen: "", proof: "" } };
  }
  function openTask(task: any, status = "") {
    sheet = { task, start: { kind: "task", title: task.title, notes: task.description ?? "", date: task.due || "",
      status: status || task.status, project: task.project || "", doneWhen: task.doneWhen || "", proof: "", was: task.status } };
  }
  async function saveSheet(d: Draft) {
    const s = sheet!;
    sheet = null;
    if (s.item) {
      const i = s.item, day = s.day;
      if (d.status !== "open" && d.status !== "done" || d.project) {
        const out = await send("promote", { day: day.day, line: i.line, text: i.text, title: d.title, notes: d.notes,
          due: d.date, status: d.status === "open" ? "inbox" : d.status, project: d.project, doneWhen: d.doneWhen, proof: d.proof });
        if (out) show(t("taskSheet.promoted"), "ok");
        return;
      }
      const body: any = { day: day.day, line: i.line, text: i.text };
      if (d.title !== i.text) body.newText = d.title;
      if ((d.status === "done") !== i.done) body.done = d.status === "done";
      if (d.notes !== (i.notes ?? "")) body.notes = d.notes;
      if (d.date && d.date !== day.day) body.newDay = d.date;
      if (Object.keys(body).length === 3) return;
      const old = { text: i.text, done: i.done, notes: i.notes };
      Object.assign(i, { text: d.title, done: d.status === "done", notes: d.notes });
      if (body.newDay) day.items = day.items.filter((x: any) => x !== i);
      const out = await send("editItem", body, () => Object.assign(i, old));
      if (out && body.newDay) show(t("tasks.moved", { day: `${dayName(body.newDay)} · ${body.newDay}` }), "ok");
      return;
    }
    const task = s.task;
    const body: any = { path: task.path, hash: task.hash };
    const now: Record<string, string> = { title: d.title, due: d.date, status: d.status === "open" ? "inbox" : d.status, project: d.project, doneWhen: d.doneWhen, notes: d.notes };
    const was: Record<string, string> = { title: task.title, due: task.due || "", status: task.status, project: task.project || "",
      doneWhen: task.doneWhen || "", notes: task.description || "" };
    for (const k of Object.keys(now)) if (now[k] !== was[k]) body[k] = now[k];
    if (d.proof.trim()) body.proof = d.proof.trim();
    if (Object.keys(body).length === 2) return;
    const before = { ...task };
    Object.assign(task, { title: d.title, due: d.date, status: d.status === "open" ? "inbox" : d.status, project: d.project, doneWhen: d.doneWhen, description: d.notes });
    const out = await send("editTask", body, () => Object.assign(task, before));
    if (out) show(t("board.saved"), "ok");
  }
  function deleteSheet() {
    const s = sheet!;
    sheet = null;
    if (s.item) removeItem(s.day, s.item); else trashTask(s.task);
  }

  let shown = $derived((p.data?.days ?? []).filter((d: any) => d.today || d.later || d.open));
  let settled = $derived((p.data?.days ?? []).filter((d: any) => !d.today && !d.later && !d.open));
  let statuses = $derived((p.data?.board?.statuses ?? []) as string[]);
</script>

{#snippet dayList(day: any)}
  <section class="day" class:today={day.today} class:late={!day.today && !day.later && day.open}>
    <h2>
      <span>{dayName(day.day)}</span><span class="muted small date">{day.path.slice(day.path.lastIndexOf("/") + 1, -3)}</span>
      {#if day.items.length}<span class="muted small count">{day.items.filter((i: any) => i.done).length}/{day.items.length}</span>{/if}
    </h2>
    {#if day.items.length}
      <ul class="rows">
        {#each day.items as i (i.line + ":" + i.text)}
          <li class="row" class:pending={i.pending}>
            <input type="checkbox" checked={i.done} disabled={readOnly || i.pending} aria-label={i.text}
              onchange={(e) => toggle(day.day, i, (e.target as HTMLInputElement).checked)} />
            <button class="rowMain" onclick={() => openItem(day, i)} disabled={i.pending}>
              <span class="rowText" class:done={i.done}>{i.text}</span>
              {#if i.notes}<span class="rowNotes">{i.notes}</span>{/if}
            </button>
            {#if !readOnly && !i.pending}
              <button class="iconBtn del" title={t("tasks.delete")} aria-label={t("tasks.delete")} onclick={() => removeItem(day, i)}>
                <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg>
              </button>
            {/if}
          </li>
        {/each}
      </ul>
    {:else}<p class="muted small none">{t("tasks.none")}</p>{/if}
  </section>
{/snippet}

<div class="tasksPage">
  <div class="head">
    <h1>{t("panel.tasks")}</h1>
    {#if p.data}<span class="muted small">{t("tasks.open", { n: p.data.openCount })}</span>{/if}
    <span class="grow"></span>
    <button class="btn ghost small" onclick={p.reload}>{t("refresh")}</button>
  </div>

  {#if !readOnly && p.data}
    <form class="quick" onsubmit={add}>
      <input class="what" type="text" maxlength="500" placeholder={t("tasks.placeholder")} bind:value={text} onkeydown={addKeys}
        aria-label={t("tasks.placeholder")} enterkeyhint="done" />
      <div class="whenBox">
        <button class="iconBtn" type="button" onclick={() => (when = shift(when, -1))} aria-label={t("tasks.dayBefore")} title={t("tasks.dayBefore")}>&#8592;</button>
        <label class="whenLabel" class:other={when !== today}>
          <span>{dayName(when)}</span>
          <input type="date" bind:value={when} required aria-label={t("taskSheet.day")} />
        </label>
        <button class="iconBtn" type="button" onclick={() => (when = shift(when, 1))} aria-label={t("tasks.dayAfter")} title={t("tasks.dayAfter")}>&#8594;</button>
      </div>
      <button class="btn addBtn" type="submit" disabled={!text.trim()} aria-label={t("tasks.add")}>
        <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
        <span class="addLabel">{t("tasks.add")}</span>
      </button>
    </form>
  {/if}

  {#if p.error}<div class="card">{p.error}</div>
  {:else if p.data}
    <div class="layout">
      <div class="days">
        {#each shown as day (day.day)}{@render dayList(day)}{/each}
        {#if settled.length}
          <details class="settled">
            <summary>{t("tasks.settled", { n: settled.length })}</summary>
            {#each settled as day (day.day)}{@render dayList(day)}{/each}
          </details>
        {/if}
      </div>

      <section class="board">
        <h2 class="boardHead">{t("board.title")} <span class="muted small">{p.data.board?.tasks?.length ?? 0}</span></h2>
        <p class="muted small boardHint">{t("taskSheet.boardHint")}</p>
        <div class="cols">
          {#each statuses as status}
            <div class="col" class:over={over === status} role="list" aria-label={t("board." + status)}
              ondragover={(e) => { if (!readOnly && dragging) { e.preventDefault(); over = status; } }}
              ondragleave={() => { if (over === status) over = ""; }}
              ondrop={(e) => { e.preventDefault(); over = ""; moveTo(dragging, status); dragging = null; }}>
              <h3>{t("board." + status)} <span class="muted">{column(status).length}</span></h3>
              {#each column(status) as task (task.path)}
                <div class="task" role="listitem" draggable={!readOnly} ondragstart={() => (dragging = task)} ondragend={() => (dragging = null)}>
                  <input type="checkbox" checked={task.status === "done"} disabled={readOnly} aria-label={task.title}
                    onchange={(e) => { const on = (e.target as HTMLInputElement).checked; (e.target as HTMLInputElement).checked = task.status === "done"; moveTo(task, on ? "done" : "active"); }} />
                  <button class="taskMain" onclick={() => openTask(task)}>
                    <span class="rowText" class:done={task.status === "done"}>{task.title}</span>
                    {#if task.description}<span class="rowNotes">{task.description}</span>{/if}
                    <span class="tags">
                      {#if task.due}<span class="tag" class:error={task.late === "late"} class:warn={task.late === "today"}>{task.due}</span>{/if}
                      {#if task.project}<span class="tag">{task.project}</span>{/if}
                    </span>
                  </button>
                </div>
              {/each}
            </div>
          {/each}
        </div>
      </section>
    </div>
  {:else}<p class="muted">{t("loading")}</p>{/if}
</div>

{#if sheet}
  <TaskSheet start={sheet.start} projects={p.data?.board?.projects ?? []} {today} {readOnly} onSave={saveSheet} onDelete={deleteSheet}
    onClose={() => (sheet = null)}
    openNote={sheet.task ? () => { const path = sheet!.task.path; sheet = null; go("notes", path); }
      : sheet.day ? () => { const path = sheet!.day.path; sheet = null; go("notes", path); } : null} />
{/if}

<style>
  .head { display: flex; align-items: baseline; gap: 0.7rem; margin-bottom: 1rem; flex-wrap: wrap; }
  .quick { position: sticky; top: calc(var(--headH, 57px) + 0.4rem); z-index: 5; display: flex; gap: 0.5rem; align-items: center; flex-wrap: wrap;
    padding: 0.5rem; margin: 0 0 1.2rem; border-radius: 14px; background: var(--c-bgAlt); border: 1px solid var(--c-border);
    box-shadow: 0 6px 20px var(--c-shadow); }
  .what { flex: 1 1 14rem; min-width: 0; border: none !important; box-shadow: none !important; background: transparent !important; font-size: 1rem; }
  .whenBox { display: flex; align-items: center; gap: 0.1rem; flex: 0 0 auto; }
  .whenLabel { position: relative; display: inline-flex; align-items: center; padding: 0.35rem 0.7rem; border-radius: 999px; border: 1px solid var(--c-border);
    font-size: 0.85rem; color: var(--c-textMuted); cursor: pointer; white-space: nowrap; }
  .whenLabel.other { color: var(--c-primary); border-color: var(--c-primary); font-weight: 600; }
  /* the real date input lies over the label: a tap opens the date picker */
  .whenLabel input { position: absolute; inset: 0; opacity: 0; width: 100%; padding: 0; cursor: pointer; }
  .whenLabel input::-webkit-calendar-picker-indicator { position: absolute; inset: 0; width: 100%; height: 100%; cursor: pointer; }
  .addBtn { flex: 0 0 auto; }
  .layout { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1.6rem; }
  .days { display: grid; gap: 1.2rem; align-content: start; }
  .day h2 { display: flex; align-items: baseline; gap: 0.5rem; font-size: 1.02rem; margin: 0 0 0.3rem; flex-wrap: wrap; }
  .day.today h2 span:first-child { color: var(--c-primary); }
  .day.late h2 span:first-child { color: var(--c-warning); }
  .count { margin-left: auto; }
  .rows { list-style: none; margin: 0; padding: 0; border-radius: 12px; border: 1px solid var(--c-border); background: var(--c-bgAlt); overflow: hidden; }
  .row { display: flex; align-items: flex-start; gap: 0.6rem; padding: 0.15rem 0.4rem 0.15rem 0.8rem; border-bottom: 1px solid var(--c-divider); }
  .row:last-child { border-bottom: none; }
  .row > input { margin-top: 0.8rem; flex: 0 0 auto; }
  .row.pending { opacity: 0.55; }
  .rowMain, .taskMain { flex: 1; min-width: 0; display: grid; gap: 0.15rem; text-align: left; background: none; border: none; padding: 0.6rem 0.2rem;
    color: var(--c-text); font: inherit; cursor: pointer; border-radius: 8px; }
  .rowMain:hover .rowText, .taskMain:hover .rowText { color: var(--c-primary); }
  .rowText { overflow-wrap: anywhere; }
  .rowText.done { text-decoration: line-through; color: var(--c-textMuted); }
  .rowNotes { font-size: 0.8rem; color: var(--c-textMuted); white-space: pre-line; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  .del { opacity: 0; margin-top: 0.35rem; transition: opacity 0.12s; }
  .row:hover .del, .row:focus-within .del { opacity: 1; }
  @media (hover: none) { .del { opacity: 0.7; } }
  .none { margin: 0.2rem 0 0; padding: 0.6rem 0.8rem; border: 1px dashed var(--c-border); border-radius: 12px; }
  .settled > summary { color: var(--c-textMuted); padding: 0.3rem 0; }
  .settled > :global(section) { margin-top: 0.8rem; }
  .boardHead { display: flex; gap: 0.5rem; align-items: baseline; font-size: 1.02rem; margin: 0; }
  .boardHint { margin: 0.2rem 0 0.7rem; }
  .cols { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(15rem, 100%), 1fr)); gap: 0.8rem; }
  .col { background: var(--c-bgAlt); border: 1px solid var(--c-border); border-radius: 12px; padding: 0.6rem; min-height: 4rem; min-width: 0; }
  .col.over { border-color: var(--c-primary); box-shadow: 0 0 0 3px var(--c-primarySoft); }
  .col h3 { font-size: 0.75rem; text-transform: uppercase; letter-spacing: 0.06em; margin: 0.1rem 0.2rem 0.5rem; color: var(--c-textMuted); }
  .task { display: flex; gap: 0.5rem; align-items: flex-start; background: var(--c-bg); border: 1px solid var(--c-divider); border-radius: 10px;
    padding: 0 0.4rem 0 0.6rem; margin-bottom: 0.45rem; }
  .task > input { margin-top: 0.75rem; flex: 0 0 auto; }
  .task[draggable="true"] { cursor: grab; }
  .taskMain { padding: 0.5rem 0.1rem; }
  .tags { display: flex; gap: 0.3rem; flex-wrap: wrap; }
  .tags:empty { display: none; }
  @media (max-width: 860px) { .quick { border-radius: 12px; } }
  @media (max-width: 480px) {
    .quick { padding: 0.4rem; }
    .what { flex-basis: 100%; }
    .whenBox { flex: 1; }
    .addLabel { display: none; }
  }
</style>
