<script lang="ts">
  import { untrack } from "svelte";
  // Tasks: bigger jobs, each its own note (tasks/, projects/<p>/), in columns by status (phone: one under the other).
  // Enter in the top line adds one; a click opens it in TaskSheet; on a PC a card can be dragged to another status.
  import { panel } from "../lib/load.svelte";
  import { t } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import { undoable } from "../lib/undo";
  import { keep, adopt, forget } from "../lib/drafts";
  import { isWaiting, type Item } from "../lib/queue";
  import Waiting from "../components/Waiting.svelte";
  import TaskSheet, { type Draft } from "../components/TaskSheet.svelte";

  const p = panel("tasks");
  const FORM = "form:task";
  let text = $state(adopt(FORM)?.text ?? "");
  $effect(() => { if (text.trim()) keep(FORM, { text }); else forget(FORM); });
  let readOnly = $derived(!!nav.status?.readOnly);
  let today = $derived(p.data?.today ?? "");

  const send = p.send;

  async function add(e: Event) {
    e.preventDefault();
    const title = text.trim();
    if (!title) return;
    text = "";  // the line has it (lib/queue.ts): the box is free for the next one
    if (!(await send("addTask", { title }, title))) text = [title, text].filter((x) => x.trim()).join(" ");  // refused, or not kept here either
  }

  // --- task notes ---
  let dragging: any = $state(null);
  let over = $state("");
  function column(status: string) { return (p.data?.tasks ?? []).filter((x: any) => x.status === status); }
  async function moveTo(task: any, status: string) {
    if (!task || task.status === status) return;
    if (status === "done" && task.doneWhen) { openTask(task, "done"); return; }  // the proof is asked in the panel
    await send("moveTask", { path: task.path, status, hash: task.hash }, task.title);
  }
  async function trashTask(task: any) {
    const out = await send("trashTask", { path: task.path, hash: task.hash }, task.title);
    if (out) undoable(t("board.trashed"), out, p.reload);
  }

  // --- the panel ---
  type Open = { start: Draft; task: any; gone?: boolean };
  let sheet = $state<Open | null>(null);
  const startOf = (task: any, status = ""): Draft => ({ kind: "task", title: task.title, notes: task.description ?? "", date: task.due || "",
    status: status || task.status, project: task.project || "", doneWhen: task.doneWhen || "", proof: "", was: task.status });
  function openTask(task: any, status = "") { sheet = { task, start: startOf(task, status) }; }
  $effect(() => {  // #tasks/<file>: from the calendar
    const task = nav.arg && (p.data?.tasks ?? []).find((x: any) => x.path === nav.arg);
    if (task) untrack(() => { nav.arg = ""; history.replaceState(history.state, "", "#tasks"); openTask(task); });
  });
  const fileOf = (x: any) => x.path.slice(x.path.lastIndexOf("/") + 1);
  async function saveSheet(d: Draft): Promise<boolean> {
    const { task, start, gone } = sheet!;
    if (gone) return !!(await send("addTask", { title: d.title, notes: d.notes, due: d.date, project: d.project, doneWhen: d.doneWhen }, d.title));
    const body: any = { path: task.path, hash: task.hash };
    const now: Record<string, string> = { title: d.title, due: d.date, status: d.status, project: d.project, doneWhen: d.doneWhen, notes: d.notes };
    const was: Record<string, string> = { title: start.title, due: start.date, status: start.was ?? start.status, project: start.project,
      doneWhen: start.doneWhen, notes: start.notes };  // only what was changed here is sent
    for (const k of Object.keys(now)) if (now[k] !== was[k]) body[k] = now[k];
    if (d.proof.trim()) body.proof = d.proof.trim();
    if (Object.keys(body).length === 2) return true;
    const out = await send("editTask", body, d.title, { form: { name: "form:" + task.path, was: JSON.stringify(start), mine: JSON.stringify(d) } });
    if (out) show(t(out.queued ? "drafts.kept" : "board.saved"), "ok");
    else if (sheet && !p.error) {  // refused, the data is new: the task as it is now; the next Save goes to that version
      const now = p.data?.tasks.find((x: any) => x.path === task.path)
        ?? p.data?.tasks.find((x: any) => fileOf(x) === fileOf(task));  // a save whose answer was lost gave it another project
      if (now) Object.assign(sheet, { task: now, start: startOf(now) });
      else { sheet.gone = true; show(t("taskSheet.gone"), "error"); }
    }
    return !!out;
  }
  /** A change that waited, into its form again: on what is there now; both notes stay when both were changed. */
  async function formAgain(x: Item) {
    const { was, mine } = x.form!, path = x.body.path;
    keep("form:" + path, { text: mine, hash: was });
    await p.reload();
    const now = p.data?.tasks.find((y: any) => y.path === path);
    if (now) { openTask(now); return; }
    sheet = { task: { path }, start: JSON.parse(was), gone: true };
    show(t("taskSheet.gone"), "error");
  }
  function deleteSheet() {
    const { task } = sheet!;
    sheet = null;
    trashTask(task);
  }

  let statuses = $derived((p.data?.statuses ?? []) as string[]);
</script>

<div class="head">
  <h1>{t("panel.tasks")}</h1>
  {#if p.data}<span class="muted small">{t("tasks.open", { n: p.data.openCount })}</span>{/if}
  <span class="grow"></span>
  <button class="iconBtn" onclick={p.reload} title={t("refresh")} aria-label={t("refresh")}>
    <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.5-5.8L20 8.5M20 4v4.5h-4.5" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
  </button>
</div>
<p class="muted small help">{t("board.help")}</p>

<Waiting kinds={["task"]} panels={["tasks"]} formFull={() => !!text.trim()} onEdit={(item) => (text = item.text)} onForm={formAgain} onOpen={(path) => go("notes", path)} />
{#if !readOnly}
  <form class="quick" onsubmit={add}>
    <input class="what" type="text" maxlength="200" placeholder={t("board.placeholder")} bind:value={text} aria-label={t("board.placeholder")} enterkeyhint="done" />
    <button class="btn addBtn" type="submit" disabled={!text.trim()} aria-label={t("tasks.add")} title={t("tasks.add")}>
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
    </button>
  </form>
{/if}
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  <div class="board">
    {#each statuses as status}
      {@const tasks = column(status)}
      <div class="col" data-status={status} class:over={over === status} class:bare={!tasks.length} role="list" aria-label={t("board." + status)}
        ondragover={(e) => { if (!readOnly && dragging) { e.preventDefault(); over = status; } }}
        ondragleave={() => { if (over === status) over = ""; }}
        ondrop={(e) => { e.preventDefault(); over = ""; moveTo(dragging, status); dragging = null; }}>
        <h2><span class="dot"></span>{t("board." + status)} <span class="muted">{tasks.length}</span></h2>
        <p class="muted small about">{t("board.about." + status)}</p>
        {#each tasks as task (task.path)}
          <div class="task" role="listitem" draggable={!readOnly && !task.group} ondragstart={() => (dragging = task)} ondragend={() => (dragging = null)}>
            <input class="tick" type="checkbox" checked={task.status === "done"} disabled={readOnly || task.group} aria-label={task.title}
              onchange={(e) => { const on = (e.target as HTMLInputElement).checked; (e.target as HTMLInputElement).checked = task.status === "done"; moveTo(task, on ? "done" : "active"); }} />
            <button class="rowMain" disabled={task.group} onclick={() => openTask(task)}>
              <span class="rowText" class:done={task.status === "done"}>{task.title}</span>
              {#if task.description}<span class="rowNotes">{task.description}</span>{/if}
              {#if task.waits}<span class="rowNotes notSent">{t("waiting.notSent")}</span>{/if}
              {#if task.due || task.project}
                <span class="rowNotes facts">
                  {#if task.due}<span class:lateDue={task.late === "late"} class:dueNow={task.late === "today"}>{task.due}</span>{/if}
                  {#if task.project}<span class="project">{task.project}</span>{/if}
                </span>
              {/if}
            </button>
          </div>
        {/each}
      </div>
    {/each}
  </div>
{:else}<p class="muted">{t("loading")}</p>{/if}

{#if sheet}
  <TaskSheet name={sheet.task.path} start={sheet.start} projects={p.data?.projects ?? []} {today} {readOnly} onSave={saveSheet} onDelete={deleteSheet}
    onClose={() => (sheet = null)}
    openNote={isWaiting(sheet.task.path) ? null : () => { const path = sheet!.task.path; sheet = null; go("notes", path); }} />
{/if}

<style>
  .head { display: flex; align-items: baseline; gap: 0.7rem; }
  .head .iconBtn { align-self: center; }
  .help { margin: 0.1rem 0 1rem; max-width: 46rem; }
  .quick { display: flex; gap: 0.5rem; align-items: center; max-width: 52rem; margin-bottom: 1.4rem; padding: 0.5rem 0.6rem; border-radius: var(--cornerXL);
    background: var(--c-bgAlt); border: 1px solid var(--c-divider); }
  .quick:focus-within { border-color: var(--c-primary); }
  .what { flex: 1; min-width: 0; border: none !important; box-shadow: none !important; background: transparent !important; font-size: 1.05rem; }
  .addBtn { flex: 0 0 auto; width: 2.6rem; height: 2.6rem; padding: 0; justify-content: center; border-radius: 50%; }
  .addBtn:disabled { background: var(--c-primarySoft); color: var(--c-primary); opacity: 1; }
  .board { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 0.8rem; align-items: start; }
  .col { --tone: var(--c-accent); min-width: 0; min-height: 12rem; padding: 0.8rem 0.7rem; border-radius: var(--cornerXL); border: 1px solid var(--c-divider); }
  .col[data-status="active"] { --tone: var(--c-primary); }
  .col[data-status="waiting"] { --tone: var(--c-warning); }
  .col[data-status="breadOnly"] { --tone: var(--c-danger); }
  .col[data-status="done"] { --tone: var(--c-textMuted); }
  .col.over { background: var(--c-primarySoft); outline: 2px dashed var(--c-primary); outline-offset: -2px; }
  .col h2 { display: flex; align-items: center; gap: 0.5rem; margin: 0; font-size: 0.95rem; }
  .about { margin: 0.1rem 0 0.6rem; font-size: 0.78rem; }
  .dot { width: 0.55rem; height: 0.55rem; border-radius: 50%; background: var(--tone); }
  .task { display: flex; gap: 0.6rem; align-items: flex-start; padding: 0 0.7rem; margin-top: 0.45rem; border-radius: var(--cornerXL); background: var(--c-bgAlt);
    border: 1px solid var(--c-divider); }
  .task > .tick { margin-top: 0.72rem; }
  .task[draggable="true"] { cursor: grab; }
  .rowMain { flex: 1; min-width: 0; display: grid; gap: 0.1rem; text-align: left; background: none; border: none; padding: 0.65rem 0;
    color: var(--c-text); font: inherit; cursor: pointer; }
  .rowMain:hover .rowText { color: var(--c-primary); }
  .rowText { overflow-wrap: anywhere; }
  .rowText.done { text-decoration: line-through; color: var(--c-textMuted); }
  .rowNotes { font-size: 0.84rem; color: var(--c-textMuted); white-space: pre-line; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  .facts { display: flex; gap: 0.2rem 0.8rem; flex-wrap: wrap; }
  .notSent { font-style: italic; }
  .project { color: var(--c-primaryText); }
  .lateDue { color: var(--c-danger); font-weight: 600; }
  .dueNow { color: var(--c-text); font-weight: 600; }
  @media (max-width: 1180px) {  /* one under the other; a status without tasks is one line */
    .board { grid-template-columns: minmax(0, 1fr); max-width: 52rem; }
    .col { min-height: 0; }
    .col.bare { opacity: 0.7; padding-block: 0.5rem; }
    .col.bare .about { display: none; }
  }
</style>
