<script lang="ts">
  import Head from "../components/Head.svelte";
  import NoteLink from "../components/NoteLink.svelte";
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText, lang } from "../lib/i18n";
  import { nav } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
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

  async function add(e: Event) {
    e.preventDefault();
    if (!text.trim() || !when) return;
    try {
      p.data = await api.act("tasks", "add", { text: text.trim(), day: when, doneWhen: details ? doneWhen.trim() : "" });
      show(t("tasks.added", { day: `${dayName(when)} · ${when}` }), "ok");
      text = ""; doneWhen = "";
    } catch (err) { show(errorText(err), "error"); }
  }
  function keys(e: KeyboardEvent) {  // Alt + up/down: day before/after, without leaving the text
    if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); when = shift(when, e.key === "ArrowUp" ? 1 : -1); }
  }
  let dragging: any = $state(null);
  let over = $state("");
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
      <h2>{dayName(day.day)} · {day.day} {#if day.items.length}<span class="muted small">{day.items.length - day.open}/{day.items.length}</span>{/if}</h2>
      {#if day.items.length}
        <ul class="list">
          {#each day.items as i}
            <li><label class="row"><input type="checkbox" checked={i.done} disabled={readOnly} onchange={(e) => toggle(day.day, i, (e.target as HTMLInputElement).checked)} /><span class="grow" class:done={i.done}>{i.text}</span></label></li>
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
{:else}<p class="muted">{t("loading")}</p>{/if}

<style>
  .entry { display: grid; gap: 0.6rem; }
  .entry .what { font-size: 1rem; }
  .when { gap: 0.4rem; align-items: center; }
  .when input[type="date"] { width: 10rem; background: var(--c-bg); color: var(--c-text); color-scheme: dark light; }
  .dayName { font-size: 0.9rem; color: var(--c-textMuted); min-width: 5rem; }
  .dayName.other { color: var(--c-primary); font-weight: 600; }
  .hint { margin: 0; }
  .settled { padding: 0.8rem 1rem; }
  .settled summary { cursor: pointer; color: var(--c-textMuted); }
  .settled > :global(section) { margin: 0.7rem 0 0; box-shadow: none; }
  .board { display: grid; grid-template-columns: repeat(auto-fit, minmax(11rem, 1fr)); gap: 0.7rem; margin-top: 0.8rem; }
  .col { background: var(--c-bg); border: 1px solid var(--c-border); border-radius: 12px; padding: 0.6rem; min-height: 5rem; }
  .col.over { border-color: var(--c-primary); box-shadow: 0 0 0 3px var(--c-primarySoft); }
  .col h3 { font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.06em; margin: 0 0 0.5rem; }
  .task { background: var(--c-bgAlt); border: 1px solid var(--c-divider); border-radius: 10px; padding: 0.5rem 0.6rem; margin-bottom: 0.5rem; cursor: grab; }
  .task .title :global(a) { font-family: inherit; font-size: 0.92rem; color: var(--c-text); }
  .task select { margin-top: 0.4rem; padding: 0.25rem 0.4rem; font-size: 0.8rem; }
  label { cursor: pointer; }
</style>
