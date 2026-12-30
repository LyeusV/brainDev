<script lang="ts">
  // Plans: a quick add line with the week under it (Enter adds to the chosen day), what is late, and the days' plan
  // items (plans/plan-<day>.md); the calendar button opens the month instead. What comes again (plans/repeats.md) stands on
  // its coming days with a sign in place of the tick. A click on an item opens it in TaskSheet; there it can become a task (Tasks screen).
  import { panel, change, SHOWN } from "../lib/load.svelte";
  import { t, lang } from "../lib/i18n";
  import { nav, go } from "../lib/nav.svelte";
  import { show } from "../lib/toast.svelte";
  import { undoable } from "../lib/undo";
  import { keep, adopt, forget } from "../lib/drafts";
  import { toHash } from "../lib/hash";
  import type { Item } from "../lib/queue";
  import { coming, daysOf, EVERY, REMIND, remindOf, shift, withRemind, type Repeat } from "../lib/repeats";
  import Calendar from "../components/Calendar.svelte";
  import Waiting from "../components/Waiting.svelte";
  import TaskSheet, { type Draft } from "../components/TaskSheet.svelte";

  const p = panel("plans");
  const FORM = "form:planItem";
  let text = $state(adopt(FORM)?.text ?? "");
  $effect(() => { if (text.trim()) keep(FORM, { text }); else forget(FORM); });
  let when = $state("");
  let shownDay = "";
  let readOnly = $derived(!!nav.status?.readOnly);
  // The add line is there at once, also without a connection: until the server has answered, today is this device's.
  const deviceDay = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  let here = $state(deviceDay());
  $effect(() => { const look = () => (here = deviceDay()); window.addEventListener(SHOWN, look); return () => window.removeEventListener(SHOWN, look); });
  let today = $derived((p.data?.today ?? here) as string);
  $effect(() => { if (today && (!when || when === shownDay)) when = today; shownDay = today; });  // after midnight: the new day

  let monthOpen = $state(false), every = $state(""), remind = $state<number | null>(null);
  let canRemind = $derived(!!p.data?.remind);
  let repeats = $derived((p.data?.repeats ?? []) as Repeat[]);
  const remindText = (n: number) => (n < 2 ? t("plans.remind." + n) : t("plans.remind.n", { n }));
  function dayName(d: string): string {
    if (!today || !d) return "";
    if (d === today) return t("tasks.today");
    if (d === shift(today, 1)) return t("tasks.tomorrow");
    if (d === shift(today, -1)) return t("tasks.yesterday");
    return new Date(d + "T00:00:00Z").toLocaleDateString(lang(), { weekday: "long", timeZone: "UTC" });
  }

  const send = p.send;

  async function add(e: Event) {
    e.preventDefault();
    if (!text.trim() || !when) return;
    const entry = text.trim(), day = when, again = every, notice = canRemind ? remind : null;
    text = ""; every = ""; remind = null;  // the line has it (lib/queue.ts): the box is free for the next one
    const out = again ? await send("addRepeat", { key: "r" + Math.random().toString(36).slice(2, 9).padEnd(7, "0"), text: entry, every: again, day, remind: notice }, entry)
      : await send("add", { text: entry, day, ...(notice === null ? {} : { notes: withRemind("", notice) }) }, entry);
    if (!out && !text.trim()) { every = again; remind = notice; }
    if (!out) text = [entry, text].filter((x) => x.trim()).join(" ");  // refused, or not kept here either: before what was typed meanwhile
    else if (day !== today) show(t("tasks.added", { day: `${dayName(day)} · ${day}` }), "ok");
  }
  function takeBack(item: Item) { text = item.text; when = item.target; }
  function addKeys(e: KeyboardEvent) {  // Alt + up/down: day after/before without leaving the text
    if (e.altKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) { e.preventDefault(); when = shift(when, e.key === "ArrowUp" ? 1 : -1); }
  }

  // --- plan items ---
  /** Which item a change is about; of: the change of this page it stands on (lib/queue.ts). */
  const about = (day: any, i: any) => ({ day: day.day, line: i.line, text: i.text, seen: i.notes ?? "", ...(i.op ? { of: i.op } : {}) });
  const toggle = (day: any, i: any, done: boolean) => send("setDone", { ...about(day, i), done }, i.text);
  async function removeItem(day: any, i: any) {
    const out = await send("deleteItem", { ...about(day, i), wasNotes: i.notes ?? "" }, i.text);
    if (out) undoable(t("tasks.deleted"), out, p.reload);
  }

  // --- the panel ---
  type Open = { name: string; start: Draft; day: any; item: any; gone?: boolean; rule?: Repeat };
  let sheet = $state<Open | null>(null);
  const startOf = (day: any, i: any): Draft => ({ kind: "item", title: i.text, notes: withRemind(i.notes ?? "", null), remind: remindOf(i.notes ?? ""), date: day.day, status: i.done ? "done" : "open",
    project: "", doneWhen: "", proof: "" });
  function openItem(day: any, i: any) {
    if (!i.group) sheet = { name: day.day + ":" + i.text, day, item: i, start: startOf(day, i) };
  }
  /** The one that comes again, from one of its days (`on`). */
  function openRule(r: Repeat, on: string) {
    sheet = { name: "repeat:" + r.key, day: { day: on }, item: { text: r.text }, rule: r,
      start: { kind: "repeat", title: r.text, notes: "", date: r.day, every: r.every, remind: r.remind, status: "", project: "", doneWhen: "", proof: "" } };
  }
  async function saveRule(d: Draft, { rule, start }: Open): Promise<boolean> {
    if (JSON.stringify(d) === JSON.stringify(start)) return true;
    return !!(await send("editRepeat", { key: rule!.key, text: d.title, every: d.every, day: d.date, remind: d.remind ?? null }, d.title));
  }
  async function skipDay() {
    const { rule, day } = sheet!;
    sheet = null;
    const body = { key: rule!.key, day: day.day };
    if (await send("skipRepeat", body, rule!.text)) show(t("plans.skipped", { day: day.day }), "info", { label: t("undo"), run: () => { send("skipRepeat", { ...body, on: false }, rule!.text); } });
  }
  async function deleteRule() {
    const { rule } = sheet!;
    sheet = null;
    const out = await send("deleteRepeat", { key: rule!.key }, rule!.text);
    if (out) undoable(t("tasks.deleted"), out, p.reload);
  }
  async function saveSheet(typed: Draft): Promise<boolean> {
    if (sheet!.rule) return saveRule(typed, sheet!);
    const { name, day, item: i, start, gone } = sheet!;
    const d = { ...typed, notes: typed.kind === "task" ? typed.notes : withRemind(typed.notes, typed.remind ?? null) }, wasNotes = i.notes ?? "";
    const form = { name: "form:" + name, was: JSON.stringify(start), mine: JSON.stringify(typed) };
    if (gone && d.kind === "item") return !!(await send("add", { text: d.title, notes: d.notes, done: d.status === "done", day: d.date || today }, d.title));
    if (gone) return !!(await change("tasks", "addTask", { title: d.title, notes: d.notes, due: d.date, project: d.project, doneWhen: d.doneWhen }, d.title));  // deleted elsewhere: a new task note
    if (d.kind === "task") {
      const { of, ...where } = about(day, i);
      const out = await send("promote", { ...where, ...(of ? { itemId: of } : {}), title: d.title, notes: d.notes,
        due: d.date, status: d.status, project: d.project, doneWhen: d.doneWhen, proof: d.proof, wasNotes }, d.title);
      if (!out) findAgain();
      if (out) show(t("taskSheet.promoted"), "ok", { label: t("open"), run: () => go("tasks") });
      return !!out;
    }
    const body: any = about(day, i), same = Object.keys(body).length;
    if (d.title !== start.title) body.newText = d.title;  // only what was changed here
    if (d.status !== start.status) body.done = d.status === "done";
    if (typed.notes !== start.notes || typed.remind !== start.remind) Object.assign(body, { notes: d.notes, wasNotes });
    if (d.date && d.date !== day.day) body.newDay = d.date;
    if (Object.keys(body).length === same) return true;
    const out = await send("editItem", body, d.title, { form });
    if (!out) findAgain();
    if (out && body.newDay) show(t("tasks.moved", { day: `${dayName(body.newDay)} · ${body.newDay}` }), "ok");
    return !!out;
  }
  function find(name: string): Open | null {
    for (const day of [...(p.data?.days ?? []), ...(p.data?.older ?? [])]) {
      const item = day.items.find((x: any) => day.day + ":" + x.text === name);
      if (item) return { name, day, item, start: startOf(day, item) };
    }
    return null;
  }
  function findAgain() {  // refused, the data is new: the item may stand on another line or have other notes now; the next Save goes there
    if (!sheet || p.error) return;
    const now = find(sheet.day.day + ":" + sheet.item.text);
    if (now) Object.assign(sheet, now, { name: sheet.name });
    else { sheet.gone = true; show(t("taskSheet.gone"), "error"); }
  }
  /** A change that waited, into its form again: on what is there now; both notes stay when both were changed. */
  async function formAgain(x: Item) {
    const { name, was, mine } = x.form!;
    keep(name, { text: mine, hash: was });
    await p.reload();
    const now = find(name.slice(5));
    if (now) { sheet = now; return; }
    const start = JSON.parse(was) as Draft;
    sheet = { name: name.slice(5), day: { day: start.date }, item: { text: start.title, line: -1 }, start, gone: true };
    show(t("taskSheet.gone"), "error");
  }
  function deleteSheet() {
    const { day, item } = sheet!;
    sheet = null;
    removeItem(day, item);
  }

  // --- the week and the lists ---
  let days = $derived((p.data?.days ?? []) as any[]);
  let week = $derived(today ? Array.from({ length: 7 }, (_, n) => shift(today, n)) : []);
  let next = $derived(today ? coming(repeats, today, today, [week.at(-1)!, ...days.map((d) => d.day)].sort().at(-1)!) : {});
  const dayOf = (d: string) => ({ day: d, path: `plans/plan-${d}.md`, items: [], today: d === today, later: d > today });
  let ahead = $derived([...days.filter((d) => d.today || d.later), ...week.filter((d) => next[d] && !days.some((x) => x.day === d)).map(dayOf)]
    .sort((a, b) => (a.day < b.day ? -1 : 1)));
  const ruleOf = (day: any, i: any) => repeats.find((r) => r.text === i.text && daysOf(r, day.day, day.day).length);
  let past = $derived(days.filter((d) => !d.today && !d.later));
  let late = $derived(past.flatMap((day) => day.items.filter((i: any) => !i.done).map((i: any) => ({ day, i }))));
  let older = $derived((p.data?.older ?? []).flatMap((day: any) => day.items.map((i: any) => ({ day, i }))) as any[]);
  const left = (d: string) => (days.find((x) => x.day === d)?.items.filter((i: any) => !i.done).length ?? 0) + (next[d]?.length ?? 0);
  const name = (day: any) => day.path.slice(day.path.lastIndexOf("/") + 1, -3);
  const weekday = (d: string) => new Date(d + "T00:00:00Z").toLocaleDateString(lang(), { weekday: "short", timeZone: "UTC" });
  function choose(d: string) {
    when = d;
    document.getElementById("day-" + d)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }
  function openMonth() {
    monthOpen = !monthOpen;
    if (!monthOpen && when < today) when = today;
  }
  async function toTomorrow(day: any) {  // the evening's button: what is not done goes to the next day
    const out = await send("moveOpen", { day: day.day, newDay: shift(today, 1) }, day.day);
    if (out?.moved) show(t("tasks.movedTomorrow", { n: out.moved }), "ok");
  }
  async function toToday(day: any, i: any) {
    const out = await send("editItem", { ...about(day, i), newDay: today }, i.text);
    if (out) show(t("tasks.movedToday"), "ok");
  }
</script>

{#snippet againSign()}<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M17 3l3 3-3 3M20 6H8a4 4 0 0 0-4 4v1M7 21l-3-3 3-3M4 18h12a4 4 0 0 0 4-4v-1" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>{/snippet}

{#snippet comingRow(r: Repeat, d: string)}
  <li class="row coming">
    <span class="again" title={t("plans." + r.every)}>{@render againSign()}</span>
    <button class="rowMain" onclick={() => openRule(r, d)}>
      <span class="rowText">{r.text}</span>
      <span class="rowNotes">{t("plans." + r.every)}{r.remind === null ? "" : " · " + t("plans.remind") + ": " + remindText(r.remind)}</span>
      {#if r.waits}<span class="rowNotes notSent">{t("waiting.notSent")}</span>{/if}
    </button>
  </li>
{/snippet}

{#snippet row(day: any, i: any, fromPast: boolean, old = false)}
  {@const plain = withRemind(i.notes ?? "", null)}
  {@const notice = remindOf(i.notes ?? "")}
  {@const rule = old ? undefined : ruleOf(day, i)}
  <li class="row" class:pending={i.group}>
    <input class="tick" type="checkbox" checked={i.done} disabled={readOnly || i.group || old} aria-label={i.text}
      onchange={(e) => toggle(day, i, (e.target as HTMLInputElement).checked)} />
    <button class="rowMain" onclick={() => openItem(day, i)} disabled={i.group || old}>
      <span class="rowText" class:done={i.done}>{i.text}</span>
      {#if plain}<span class="rowNotes">{plain}</span>{/if}
      {#if notice !== null && !i.done}<span class="rowNotes">{t("plans.remind")}: {remindText(notice)}</span>{/if}
      {#if i.waits}<span class="rowNotes notSent">{t("waiting.notSent")}</span>{/if}
      {#if fromPast}<span class="rowNotes">{dayName(day.day)} · {name(day)}</span>{/if}
    </button>
    {#if fromPast && !readOnly && !i.group}<button class="pick toToday" onclick={() => toToday(day, i)}>{t("tasks.toToday")}</button>{/if}
    {#if rule}<button class="iconBtn ofRule" title={t("plans.repeat")} aria-label={`${t("plans.repeat")}: ${i.text}`} onclick={() => openRule(rule, "")}>{@render againSign()}</button>{/if}
    {#if !readOnly && !i.group && !fromPast && !old}
      <button class="iconBtn del" title={t("tasks.delete")} aria-label={t("tasks.delete")} onclick={() => removeItem(day, i)}>
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg>
      </button>
    {/if}
  </li>
{/snippet}

{#snippet dayList(day: any, comes: Repeat[] = [], due: any[] = [], old = false)}
  {@const done = day.items.filter((i: any) => i.done).length}
  <section class="day" class:today={day.today} id={"day-" + day.day}>
    <header class="dayHead">
      <h2>{dayName(day.day)}</h2>
      <a class="dayFile" href={toHash("notes", day.path)} title={t("taskSheet.openNote")} onclick={(e) => { e.preventDefault(); go("notes", day.path); }}>{name(day)}</a>
      {#if day.items.length}<span class="muted small count">{done}/{day.items.length}</span>{/if}
      {#if day.today && !readOnly && day.rest}<button class="pick toTomorrow" title={t("tasks.toTomorrowHelp")} onclick={() => toTomorrow(day)}>{t("tasks.toTomorrow")}</button>{/if}
    </header>
    {#if day.today && day.items.length}<div class="progress" aria-hidden="true"><span style:width={`${(100 * done) / day.items.length}%`}></span></div>{/if}
    {#if day.items.length || comes.length || due.length}
      <ul class="rows">{#each day.items as i ((i.line < 0 ? i.op : i.line) + ":" + i.text)}{@render row(day, i, false, old)}{/each}
        {#each comes as r (r.key)}{@render comingRow(r, day.day)}{/each}
        {#each due as x (x.path)}<li class="row"><span class="again task" title={t("plans.due")}></span><button class="rowMain" onclick={() => go("tasks", x.path)}>
          <span class="rowText">{x.title}</span><span class="rowNotes">{t("plans.due")}</span></button></li>{/each}</ul>
    {:else}<p class="muted small none">{t(day.busy ? "error.busy" : "tasks.none")}</p>{/if}
  </section>
{/snippet}

<div class="plansPage">
  <div class="head">
    <h1>{t("panel.plans")}</h1>
    {#if p.data}<span class="muted small">{t("tasks.open", { n: p.data.openCount })}</span>{/if}
    <span class="grow"></span>
    {#if monthOpen || readOnly}<button class="iconBtn" class:on={monthOpen} aria-pressed={monthOpen} onclick={openMonth} title={t("plans.calendar")} aria-label={t("plans.calendar")}>
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M5 6h14v14H5zM5 10h14M9 3v4M15 3v4M8.5 13.5h.01M12 13.5h.01M15.5 13.5h.01M8.5 16.7h.01M12 16.7h.01" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
    </button>{/if}
    <button class="iconBtn" onclick={p.reload} title={t("refresh")} aria-label={t("refresh")}>
      <svg viewBox="0 0 24 24" width="19" height="19" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.5-5.8L20 8.5M20 4v4.5h-4.5" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
    </button>
  </div>

  <Waiting kinds={["plan"]} panels={["plans"]} formFull={() => !!text.trim()} onEdit={takeBack} onForm={formAgain} />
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
        {#if text.trim() || every || remind !== null}
          <div class="more">
            <label><span class="small muted">{t("plans.repeat")}</span>
              <select bind:value={every}><option value="">{t("plans.never")}</option>{#each EVERY as e}<option value={e}>{t("plans." + e)}</option>{/each}</select></label>
            {#if canRemind}<label><span class="small muted">{t("plans.remind")}</span>
              <select bind:value={remind}><option value={null}>{t("plans.remind.no")}</option>{#each REMIND as n}<option value={n}>{remindText(n)}</option>{/each}</select></label>{/if}
          </div>
        {/if}
        {#if !monthOpen}<div class="week" role="group" aria-label={t("taskSheet.day")}>
          {#each week as d (d)}
            <button type="button" class="wd" class:on={when === d} class:now={d === today} aria-pressed={when === d} title={d} aria-label={`${dayName(d)} ${d}`} onclick={() => choose(d)}>
              <span class="wdName">{weekday(d)}</span><span class="wdNum">{Number(d.slice(8))}</span><span class="wdDot" class:has={left(d) > 0}></span>
            </button>
          {/each}
          <button type="button" class="wd other" class:on={!!when && !week.includes(when)} title={t("plans.calendar")} aria-label={t("plans.calendar")} onclick={openMonth}>
            {#if when && !week.includes(when)}<span class="wdName">{weekday(when)}</span><span class="wdNum">{when.slice(5)}</span>
            {:else}<svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M5 6h14v14H5zM5 10h14M9 3v4M15 3v4" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>{/if}
          </button>
        </div>{/if}
      </form>
    {/if}
    {#if p.error}<div class="card">{p.error}</div>
    {:else if p.data && monthOpen}
      <Calendar chosen={when} {today} since={p.data.since ?? shift(today, -14)} {days} {repeats} onChoose={(d) => (when = d)}>
        {#snippet children(day: any, due: any[], old: boolean, failed: string)}
          {#if !failed || day || !old}{@render dayList(day ?? dayOf(when), coming(repeats, today, when, when)[when], due, old)}{/if}
        {/snippet}
      </Calendar>
    {:else if p.data}
      {#if late.length || older.length}
        <section class="day late">
          <header class="dayHead"><h2>{t("tasks.late")}</h2><span class="muted small count">{late.length + older.length}</span></header>
          {#if late.length}<ul class="rows">{#each late as x (x.day.day + ":" + (x.i.line < 0 ? x.i.op : x.i.line) + ":" + x.i.text)}{@render row(x.day, x.i, true)}{/each}</ul>{/if}
          {#if older.length}
            <details class="settled older">
              <summary>{t("tasks.older", { n: older.length })}</summary>
              <ul class="rows">{#each older as x (x.day.day + ":" + (x.i.line < 0 ? x.i.op : x.i.line) + ":" + x.i.text)}{@render row(x.day, x.i, true)}{/each}</ul>
            </details>
          {/if}
        </section>
      {/if}
      {#each ahead as day (day.day)}{@render dayList(day, next[day.day])}{/each}
      {#if past.length}
        <details class="settled">
          <summary>{t("tasks.settled", { n: past.length })}</summary>
          {#each past as day (day.day)}{@render dayList(day)}{/each}
        </details>
      {/if}
    {:else}<p class="muted">{t("loading")}</p>{/if}
  </div>
</div>

{#if sheet}
  <TaskSheet name={sheet.name} start={sheet.start} projects={p.data?.projects ?? []} {today} {readOnly} {canRemind} onSave={saveSheet} onDelete={sheet.rule ? deleteRule : deleteSheet}
    onSkip={sheet.rule && sheet.day.day ? skipDay : null}
    onClose={() => (sheet = null)}
    openNote={sheet.rule ? null : () => { const path = sheet!.day.path; sheet = null; go("notes", path); }} />
{/if}

<style>
  .head { display: flex; align-items: baseline; gap: 0.7rem; margin-bottom: 1rem; }
  .head .iconBtn { align-self: center; }
  .plansPage { max-width: 52rem; margin: 0 auto; }
  .days { display: grid; grid-template-columns: minmax(0, 1fr); gap: 1.8rem; align-content: start; }

  .quick { display: grid; grid-template-columns: minmax(0, 1fr); gap: 0.5rem; padding: 0.6rem; border-radius: var(--cornerXL); background: var(--c-bgAlt); border: 1px solid var(--c-divider); }
  .quick:focus-within { border-color: var(--c-primary); }
  .line { display: flex; gap: 0.5rem; align-items: center; }
  .what { flex: 1; min-width: 0; border: none !important; box-shadow: none !important; background: transparent !important; font-size: 1.05rem; }
  .addBtn { flex: 0 0 auto; width: 2.6rem; height: 2.6rem; padding: 0; justify-content: center; border-radius: 50%; }
  .addBtn:disabled { background: var(--c-primarySoft); color: var(--c-primary); opacity: 1; }
  .more { display: flex; gap: 0.5rem 1rem; flex-wrap: wrap; padding: 0 0.3rem; }
  .more label { display: flex; gap: 0.5rem; align-items: center; flex: 1 1 12rem; min-width: 0; }
  .more select { flex: 1; min-width: 0; }
  .head .iconBtn.on { color: var(--c-primary); background: var(--c-primarySoft); }
  .week { display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); gap: 0.2rem; }
  .wd { position: relative; display: grid; justify-items: center; align-content: center; gap: 0.1rem; min-width: 0; min-height: 3.7rem; padding: 0.35rem 0; border: none;
    border-radius: var(--cornerL); background: none; color: var(--c-text); font: inherit; cursor: pointer; }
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
  .wd:focus-visible { outline: 2px solid var(--c-primary); outline-offset: 1px; }

  .day { scroll-margin-top: calc(var(--headH, 57px) + 1rem); min-width: 0; }
  .dayHead { display: flex; align-items: baseline; gap: 0.6rem; flex-wrap: wrap; margin-bottom: 0.2rem; }
  .dayHead h2 { margin: 0; font-size: 1.1rem; }
  .day.today .dayHead h2 { font-size: 1.35rem; letter-spacing: -0.01em; }
  .dayFile { font-size: 0.85rem; color: var(--c-textMuted); }
  .dayFile:hover { color: var(--c-primary); text-decoration: underline; }
  .count { margin-left: auto; font-variant-numeric: tabular-nums; }
  .progress { height: 4px; border-radius: 4px; background: var(--c-primarySoft); overflow: hidden; margin: 0.4rem 0 0.3rem; }
  .progress span { display: block; height: 100%; border-radius: 4px; background: var(--c-primary); transition: width 0.25s; }
  .late { padding: 0.8rem 1rem 0.3rem; border-radius: var(--cornerXL); background: color-mix(in srgb, var(--c-warning) 12%, var(--c-bg)); }
  .rows { list-style: none; margin: 0; padding: 0; }
  .row { display: flex; align-items: flex-start; gap: 0.75rem; border-bottom: 1px solid var(--c-divider); }
  .row:last-child { border-bottom: none; }
  .late .row { border-color: color-mix(in srgb, var(--c-warning) 30%, transparent); }
  .row > .tick { margin-top: 0.72rem; }
  .row.pending { opacity: 0.55; }
  .notSent { color: var(--c-warningText, var(--c-textMuted)); font-style: italic; }
  .rowMain { flex: 1; min-width: 0; display: grid; gap: 0.1rem; text-align: left; background: none; border: none; padding: 0.65rem 0;
    color: var(--c-text); font: inherit; cursor: pointer; }
  .rowMain:hover .rowText { color: var(--c-primary); }
  .rowText { overflow-wrap: anywhere; }
  .rowText.done { text-decoration: line-through; color: var(--c-textMuted); }
  .rowNotes { font-size: 0.84rem; color: var(--c-textMuted); white-space: pre-line; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2;
    -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  .again { flex: 0 0 auto; width: 1.25rem; margin-top: 0.75rem; color: var(--c-textMuted); display: grid; place-items: center; }
  .again.task::before { content: ""; width: 0.6rem; height: 0.6rem; margin-top: 0.35rem; background: var(--c-warning); border-radius: 1px; }
  .ofRule { flex: 0 0 auto; margin-top: 0.4rem; color: var(--c-textMuted); }
  .toToday { flex: 0 0 auto; margin-top: 0.55rem; background: var(--c-bg); }
  .del { opacity: 0; margin-top: 0.4rem; transition: opacity 0.12s; }
  .row:hover .del, .row:focus-within .del { opacity: 1; }
  @media (hover: none) { .del { display: none; } }  /* phones: delete is in the task's own page */
  .none { margin: 0.4rem 0 0; }
  .settled > summary { color: var(--c-textMuted); padding: 0.3rem 0; font-size: 0.9rem; }
  .settled > :global(section) { margin-top: 1.1rem; }

</style>
