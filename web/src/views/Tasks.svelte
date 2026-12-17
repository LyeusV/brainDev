<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText } from "../lib/i18n";
  import { nav } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  const p = panel("tasks");
  let text = $state("");
  let readOnly = $derived(!!nav.status?.readOnly);

  async function add(e: Event) {
    e.preventDefault();
    if (!text.trim()) return;
    try { p.data = await api.act("tasks", "add", { text: text.trim() }); text = ""; } catch (err) { show(errorText(err), "error"); }
  }
  let newTask = $state(""), newDue = $state(""), newWhen = $state("");
  let dragging: any = $state(null);
  let over = $state("");
  async function addTask(e: Event) {
    e.preventDefault();
    if (!newTask.trim()) return;
    try {
      p.data = await api.act("tasks", "addTask", { title: newTask.trim(), due: newDue, doneWhen: newWhen.trim() });
      newTask = ""; newDue = ""; newWhen = "";
    } catch (err) { show(errorText(err), "error"); }
  }
  async function moveTo(task: any, status: string) {
    if (!task || task.status === status) return;
    let proof = "";
    if (status === "done" && task.doneWhen) {
      proof = prompt(t("board.proof", { when: task.doneWhen })) ?? "";
      if (!proof.trim()) return;
    }
    try { p.data = await api.act("tasks", "moveTask", { path: task.path, status, hash: task.hash, proof }); }
    catch (err) { show(errorText(err), "error"); p.reload(); }
  }
  function column(status: string) { return (p.data?.board?.tasks ?? []).filter((x: any) => x.status === status); }
  async function toggle(day: string, i: any, done: boolean) {
    try { p.data = await api.act("tasks", "setDone", { day, line: i.line, text: i.text, done }); }
    catch (err) { show(errorText(err), "error"); p.reload(); }
  }
</script>

<Head title={t("panel.tasks")} onRefresh={p.reload} />
{#if p.error}<div class="card">{p.error}</div>
{:else if p.data}
  <p class="muted">{t("tasks.open", { n: p.data.openCount })}</p>
  {#if !readOnly}
    <form class="add card" onsubmit={add}>
      <input type="text" maxlength="500" placeholder={t("tasks.placeholder")} bind:value={text} aria-label={t("tasks.placeholder")} />
      <button class="btn" type="submit">{t("tasks.add")}</button>
    </form>
  {/if}
  <section class="card">
    <h2>{t("board.title")}</h2>
    {#if !readOnly}
      <form class="add" onsubmit={addTask}>
        <input type="text" maxlength="300" placeholder={t("board.placeholder")} bind:value={newTask} aria-label={t("board.placeholder")} />
        <input type="date" bind:value={newDue} aria-label={t("board.due")} title={t("board.due")} />
        <input type="text" maxlength="300" placeholder={t("board.doneWhen")} bind:value={newWhen} aria-label={t("board.doneWhen")} />
        <button class="btn" type="submit">{t("tasks.add")}</button>
      </form>
    {/if}
    <div class="board">
      {#each p.data.board?.statuses ?? [] as status}
        <div class="col" class:over={over === status} role="list" aria-label={t("board." + status)}
          ondragover={(e) => { if (!readOnly) { e.preventDefault(); over = status; } }}
          ondragleave={() => { if (over === status) over = ""; }}
          ondrop={(e) => { e.preventDefault(); over = ""; moveTo(dragging, status); dragging = null; }}>
          <h3>{t("board." + status)} <span class="muted">{column(status).length}</span></h3>
          {#each column(status) as task (task.path)}
            <div class="task" role="listitem" draggable={!readOnly} ondragstart={() => (dragging = task)}>
              <div class="title"><NoteLink path={task.path} label={task.title} /></div>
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
            </div>
          {/each}
        </div>
      {/each}
    </div>
  </section>
  {#each p.data.days as day}
    <section class="card">
      <h2>{day.today ? `${t("tasks.today")} · ${day.day}` : day.day}</h2>
      {#if day.items.length}
        <ul class="list">
          {#each day.items as i}
            <li><label class="row"><input type="checkbox" checked={i.done} disabled={readOnly} onchange={(e) => toggle(day.day, i, (e.target as HTMLInputElement).checked)} /><span class="grow" class:done={i.done}>{i.text}</span></label></li>
          {/each}
        </ul>
      {:else}<p class="muted">{t("tasks.none")}</p>{/if}
      <NoteLink path={day.path} />
    </section>
  {/each}
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  .add { display: flex; gap: 0.6rem; flex-wrap: wrap; }
  .add input[type="text"] { flex: 1 1 12rem; }
  .add input[type="date"] { flex: 0 0 10rem; }
  .board { display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr)); gap: 0.7rem; margin-top: 0.8rem; }
  .col { background: var(--c-bg); border: 1px solid var(--c-border); border-radius: 12px; padding: 0.6rem; min-height: 5rem; }
  .col.over { border-color: var(--c-primary); box-shadow: 0 0 0 3px var(--c-primarySoft); }
  .col h3 { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.06em; margin: 0 0 0.5rem; }
  .task { background: var(--c-bgAlt); border: 1px solid var(--c-divider); border-radius: 10px; padding: 0.5rem 0.6rem; margin-bottom: 0.5rem; cursor: grab; }
  .task .title :global(a) { font-family: inherit; font-size: 0.92rem; color: var(--c-text); }
  .add input[type="date"] { background: var(--c-bg); color: var(--c-text); color-scheme: dark light; }
  .task select { margin-top: 0.4rem; padding: 0.25rem 0.4rem; font-size: 0.8rem; }
  label { cursor: pointer; }
</style>
