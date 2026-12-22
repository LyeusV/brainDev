<script lang="ts">
  // Tasks: a quick add line with the week under it (Enter adds to the chosen day), what is late, the days' plan items
  // (plans/plan-<day>.md), and beside them the task notes by status (narrow screens: a switch between the two). A click
  // on a task opens it in TaskSheet: a wide panel (PC) or a full page (phone).
  import { panel } from "../lib/load.svelte";
  import { api } from "../lib/api";
  import { t, errorText, lang } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import TaskSheet, { type Draft } from "../components/TaskSheet.svelte";

  import { remember, recall } from "../lib/settings.svelte";

  const p = panel("tasks");
  let tab = $state(recall("tasksTab") === "notes" ? "notes" : "days");
  function showTab(x: string) { tab = x; remember("tasksTab", x); }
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

  // --- the week and the lists ---
  let days = $derived((p.data?.days ?? []) as any[]);
  let week = $derived(today ? Array.from({ length: 7 }, (_, n) => shift(today, n)) : []);
  let ahead = $derived(days.filter((d) => d.today || d.later));
  let past = $derived(days.filter((d) => !d.today && !d.later));
  let late = $derived(past.flatMap((day) => day.items.filter((i: any) => !i.done).map((i: any) => ({ day, i }))));
  const left = (d: string) => days.find((x) => x.day === d)?.items.filter((i: any) => !i.done).length ?? 0;
  const name = (day: any) => day.path.slice(day.path.lastIndexOf("/") + 1, -3);
  const weekday = (d: string) => new Date(d + "T00:00:00Z").toLocaleDateString(lang(), { weekday: "short", timeZone: "UTC" });
  function choose(d: string) {
    when = d;
    document.getElementById("day-" + d)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  async function toToday(day: any, i: any) {
    day.items = day.items.filter((x: any) => x !== i);
    const out = await send("editItem", { day: day.day, line: i.line, text: i.text, newDay: today });
    if (out) show(t("tasks.movedToday"), "ok");
  }
  let statuses = $derived((p.data?.board?.statuses ?? []) as string[]);
</script>

{#snippet row(day: any, i: any, fromPast: boolean)}
  <li class="row" class:pending={i.pending}>
    <input class="tick" type="checkbox" checked={i.done} disabled={readOnly || i.pending} aria-label={i.text}
      onchange={(e) => toggle(day.day, i, (e.target as HTMLInputElement).checked)} />
    <button class="rowMain" onclick={() => openItem(day, i)} disabled={i.pending}>
      <span class="rowText" class:done={i.done}>{i.text}</span>
      {#if i.notes}<span class="rowNotes">{i.notes}</span>{/if}
      {#if fromPast}<span class="rowNotes">{dayName(day.day)} · {name(day)}</span>{/if}
    </button>
    {#if fromPast && !readOnly}<button class="pick toToday" onclick={() => toToday(day, i)}>{t("tasks.toToday")}</button>{/if}
    {#if !readOnly && !i.pending && !fromPast}
      <button class="iconBtn del" title={t("tasks.delete")} aria-label={t("tasks.delete")} onclick={() => removeItem(day, i)}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg>
      </button>
    {/if}
  </li>
{/snippet}

{#snippet dayList(day: any)}
  {@const done = day.items.filter((i: any) => i.done).length}
  <section class="day" class:today={day.today} id={"day-" + day.day}>
    <header class="dayHead">
      <h2>{dayName(day.day)}</h2>
      <a class="dayFile" href={"#notes/" + day.path} title={t("taskSheet.openNote")} onclick={(e) => { e.preventDefault(); go("notes", day.path); }}>{name(day)}</a>
      {#if day.items.length}<span class="muted small count">{done}/{day.items.length}</span>{/if}
    </header>
    {#if day.today && day.items.length}<div class="progress" aria-hidden="true"><span style:width={`${(100 * done) / day.items.length}%`}></span></div>{/if}
    {#if day.items.length}
      <ul class="rows">{#each day.items as i (i.line + ":" + i.text)}{@render row(day, i, false)}{/each}</ul>
    {:else}<p class="muted small none">{t("tasks.none")}</p>{/if}
  </section>
{/snippet}

<div class="tasksPage">
  <div class="head">
    <h1>{t("panel.tasks")}</h1>
    {#if p.data}<span class="muted small">{t("tasks.open", { n: p.data.openCount })}</span>{/if}
    <span class="grow"></span>
    <button class="iconBtn" onclick={p.reload} title={t("refresh")} aria-label={t("refresh")}>
      <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.5-5.8L20 8.5M20 4v4.5h-4.5" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
    </button>
  </div>

  {#if p.data}
    <div class="switch" role="group" aria-label={t("panel.tasks")}>
      <button class="pick" class:on={tab === "days"} aria-pressed={tab === "days"} onclick={() => showTab("days")}>{t("tasks.days")}</button>
      <button class="pick" class:on={tab === "notes"} aria-pressed={tab === "notes"} onclick={() => showTab("notes")}>{t("board.title")} {p.data.board?.tasks?.length ?? 0}</button>
    </div>
  {/if}

  {#if p.error}<div class="card">{p.error}</div>
  {:else if p.data}
    <div class="layout" class:onlyDays={tab === "days"} class:onlyNotes={tab === "notes"}>
      <div class="days">
        {#if !readOnly}
          <form class="quick" onsubmit={add}>
            <div class="line">
              <input class="what" type="text" maxlength="500" placeholder={t("tasks.placeholder")} bind:value={text} onkeydown={addKeys}
                aria-label={t("tasks.placeholder")} enterkeyhint="done" />
              <button class="btn addBtn" type="submit" disabled={!text.trim()} aria-label={t("tasks.add")} title={t("tasks.add")}>
                <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg>
              </button>
            </div>
            <div class="week" role="group" aria-label={t("taskSheet.day")}>
              {#each week as d (d)}
                <button type="button" class="wd" class:on={when === d} class:now={d === today} aria-pressed={when === d} title={d} aria-label={`${dayName(d)} ${d}`} onclick={() => choose(d)}>
                  <span class="wdName">{weekday(d)}</span><span class="wdNum">{Number(d.slice(8))}</span><span class="wdDot" class:has={left(d) > 0}></span>
                </button>
              {/each}
              <label class="wd other" class:on={!!when && !week.includes(when)} title={t("tasks.otherDay")}>
                {#if when && !week.includes(when)}<span class="wdName">{weekday(when)}</span><span class="wdNum">{when.slice(5)}</span>
                {:else}<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M5 6h14v14H5zM5 10h14M9 3v4M15 3v4" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>{/if}
                <input type="date" bind:value={when} required aria-label={t("tasks.otherDay")} />
              </label>
            </div>
          </form>
        {/if}
        {#if late.length}
          <section class="day late">
            <header class="dayHead"><h2>{t("tasks.late")}</h2><span class="muted small count">{late.length}</span></header>
            <ul class="rows">{#each late as x (x.day.day + ":" + x.i.line + ":" + x.i.text)}{@render row(x.day, x.i, true)}{/each}</ul>
          </section>
        {/if}
        {#each ahead as day (day.day)}{@render dayList(day)}{/each}
        {#if past.length}
          <details class="settled">
            <summary>{t("tasks.settled", { n: past.length })}</summary>
            {#each past as day (day.day)}{@render dayList(day)}{/each}
          </details>
        {/if}
      </div>

      <section class="board">
        <header class="dayHead"><h2>{t("board.title")}</h2><span class="muted small count">{p.data.board?.tasks?.length ?? 0}</span></header>
        <p class="muted small boardHint">{t("taskSheet.boardHint")}</p>
        {#each statuses as status}
          {@const tasks = column(status)}
          <div class="col" data-status={status} class:over={over === status} class:bare={!tasks.length} role="list" aria-label={t("board." + status)}
            ondragover={(e) => { if (!readOnly && dragging) { e.preventDefault(); over = status; } }}
            ondragleave={() => { if (over === status) over = ""; }}
            ondrop={(e) => { e.preventDefault(); over = ""; moveTo(dragging, status); dragging = null; }}>
            <h3><span class="dot"></span>{t("board." + status)} <span class="muted">{tasks.length}</span></h3>
            {#each tasks as task (task.path)}
              <div class="task" role="listitem" draggable={!readOnly} ondragstart={() => (dragging = task)} ondragend={() => (dragging = null)}>
                <input class="tick" type="checkbox" checked={task.status === "done"} disabled={readOnly} aria-label={task.title}
                  onchange={(e) => { const on = (e.target as HTMLInputElement).checked; (e.target as HTMLInputElement).checked = task.status === "done"; moveTo(task, on ? "done" : "active"); }} />
                <button class="rowMain" onclick={() => openTask(task)}>
                  <span class="rowText" class:done={task.status === "done"}>{task.title}</span>
                  {#if task.description}<span class="rowNotes">{task.description}</span>{/if}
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
  .head { display: flex; align-items: baseline; gap: 0.7rem; margin-bottom: 1rem; }
  .head .iconBtn { align-self: center; }
  .switch { display: none; gap: 0.4rem; margin-bottom: 1rem; flex-wrap: wrap; }
  .switch .pick { padding: 0.4rem 1rem; font-size: 0.92rem; }
  .layout { display: grid; grid-template-columns: minmax(0, 1.55fr) minmax(17rem, 1fr); gap: clamp(1.5rem, 4vw, 3.5rem); align-items: start; }
  .days { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1.8rem; align-content: start; }

  .quick { display: grid; grid-template-columns: minmax(0, 1fr); gap: 0.5rem; padding: 0.6rem; border-radius: 18px; background: var(--c-bgAlt); border: 1px solid var(--c-divider); }
  .quick:focus-within { border-color: var(--c-primary); }
  .line { display: flex; gap: 0.5rem; align-items: center; }
  .what { flex: 1; min-width: 0; border: none !important; box-shadow: none !important; background: transparent !important; font-size: 1.05rem; }
  .addBtn { flex: 0 0 auto; width: 2.6rem; height: 2.6rem; padding: 0; justify-content: center; border-radius: 50%; }
  .addBtn:disabled { background: var(--c-primarySoft); color: var(--c-primary); opacity: 1; }
  .week { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 0.2rem; }
  .wd { position: relative; display: grid; justify-items: center; align-content: center; gap: 0.1rem; min-width: 0; min-height: 3.7rem; padding: 0.35rem 0; border: none;
    border-radius: 12px; background: none; color: var(--c-text); font: inherit; cursor: pointer; }
  .wd:hover { background: var(--c-primarySoft); }
  .wdName { font-size: min(0.72rem, 3vw); color: var(--c-textMuted); max-width: 100%; overflow: hidden; }
  .wdNum { font-weight: 600; font-size: min(1.02rem, 4.4vw); line-height: 1.2; font-variant-numeric: tabular-nums; }
  .wd.now .wdNum { color: var(--c-primary); }
  .wdDot { width: 5px; height: 5px; border-radius: 50%; }
  .wdDot.has { background: var(--c-accent); }
  .wd.on { background: var(--c-primary); }
  .wd.on :is(.wdName, .wdNum) { color: var(--c-onPrimary); }
  .wd.on .wdDot.has { background: var(--c-onPrimary); }
  .other { color: var(--c-textMuted); }
  .other.on .wdNum { font-size: min(0.85rem, 3.4vw); }
  .wd:focus-visible, .other:focus-within { outline: 2px solid var(--c-primary); outline-offset: 1px; }
  /* the browser's own date picker lies invisibly over the calendar button */
  .other input { position: absolute; inset: 0; opacity: 0; width: 100%; height: 100%; padding: 0; cursor: pointer; }
  .other input::-webkit-calendar-picker-indicator { position: absolute; inset: 0; width: 100%; height: 100%; cursor: pointer; }

  .day { scroll-margin-top: calc(var(--headH, 57px) + 1rem); min-width: 0; }
  .dayHead { display: flex; align-items: baseline; gap: 0.6rem; flex-wrap: wrap; margin-bottom: 0.2rem; }
  .dayHead h2 { margin: 0; font-size: 1.1rem; }
  .day.today .dayHead h2 { font-size: 1.35rem; letter-spacing: -0.01em; }
  .dayFile { font-size: 0.85rem; color: var(--c-textMuted); }
  .dayFile:hover { color: var(--c-primary); text-decoration: underline; }
  .count { margin-left: auto; font-variant-numeric: tabular-nums; }
  .progress { height: 4px; border-radius: 4px; background: var(--c-primarySoft); overflow: hidden; margin: 0.4rem 0 0.3rem; }
  .progress span { display: block; height: 100%; border-radius: 4px; background: var(--c-primary); transition: width 0.25s; }
  .late { padding: 0.8rem 1rem 0.3rem; border-radius: 18px; background: color-mix(in srgb, var(--c-warning) 12%, var(--c-bg)); }
  .rows { list-style: none; margin: 0; padding: 0; }
  .row { display: flex; align-items: flex-start; gap: 0.75rem; border-bottom: 1px solid var(--c-divider); }
  .row:last-child { border-bottom: none; }
  .late .row { border-color: color-mix(in srgb, var(--c-warning) 30%, transparent); }
  .row > .tick { margin-top: 0.72rem; }
  .row.pending { opacity: 0.55; }
  .rowMain { flex: 1; min-width: 0; display: grid; gap: 0.1rem; text-align: left; background: none; border: none; padding: 0.65rem 0;
    color: var(--c-text); font: inherit; cursor: pointer; }
  .rowMain:hover .rowText { color: var(--c-primary); }
  .rowText { overflow-wrap: anywhere; }
  .rowText.done { text-decoration: line-through; color: var(--c-textMuted); }
  .rowNotes { font-size: 0.84rem; color: var(--c-textMuted); white-space: pre-line; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  .toToday { flex: 0 0 auto; margin-top: 0.55rem; background: var(--c-bg); }
  .del { opacity: 0; margin-top: 0.4rem; transition: opacity 0.12s; }
  .row:hover .del, .row:focus-within .del { opacity: 1; }
  @media (hover: none) { .del { display: none; } }  /* phones: delete is in the task's own page */
  .none { margin: 0.4rem 0 0; }
  .settled > summary { color: var(--c-textMuted); padding: 0.3rem 0; font-size: 0.9rem; }
  .settled > :global(section) { margin-top: 1.1rem; }

  .board { min-width: 0; }
  .boardHint { margin: 0.1rem 0 0.8rem; }
  .col { --tone: var(--c-accent); padding: 0.5rem 0.6rem; margin: 0 -0.6rem; border-radius: 14px; }
  .col[data-status="active"] { --tone: var(--c-primary); }
  .col[data-status="waiting"] { --tone: var(--c-warning); }
  .col[data-status="blocked"] { --tone: var(--c-danger); }
  .col[data-status="done"], .col[data-status="cancelled"] { --tone: var(--c-textMuted); }
  .col.over { background: var(--c-primarySoft); outline: 2px dashed var(--c-primary); outline-offset: -2px; }
  .col.bare { opacity: 0.65; }
  .col h3 { display: flex; align-items: center; gap: 0.5rem; margin: 0 0 0.2rem; font-size: 0.85rem; }
  .dot { width: 0.55rem; height: 0.55rem; border-radius: 50%; background: var(--tone); }
  .task { display: flex; gap: 0.7rem; align-items: flex-start; padding: 0 0.8rem; margin-top: 0.4rem; border-radius: 14px; background: var(--c-bgAlt);
    border: 1px solid var(--c-divider); }
  .task > .tick { margin-top: 0.72rem; }
  .task[draggable="true"] { cursor: grab; }
  .facts { display: flex; gap: 0.2rem 0.8rem; flex-wrap: wrap; }
  .project { color: var(--c-primaryText); }
  .lateDue { color: var(--c-danger); font-weight: 600; }
  .dueNow { color: var(--c-text); font-weight: 600; }
  @media (max-width: 1080px) {
    .switch { display: flex; }
    .layout { grid-template-columns: minmax(0, 1fr); }
    .onlyDays > .board, .onlyNotes > .days { display: none; }
    .board > .dayHead, .col.bare { display: none; }
    .days { gap: 1.5rem; }
  }
</style>
