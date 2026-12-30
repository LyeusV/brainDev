<script lang="ts">
  // A month of the plan: a dot on the days with something on them (plan items, and in another colour the due dates of the
  // Tasks screen). A touch chooses a day; what is on it is shown below, by the screen that uses this (children).
  import { untrack, type Snippet } from "svelte";
  import { errorText, lang, t } from "../lib/i18n";
  import { onArrived } from "../lib/queue";
  import { panel } from "../lib/load.svelte";
  import { view } from "../lib/view";
  import { coming, monthShift, weeksOf, type Repeat } from "../lib/repeats";

  let { chosen, today, since, days, repeats, onChoose, children }: { chosen: string; today: string; since: string; days: any[]; repeats: Repeat[];
    onChoose: (day: string) => void; children: Snippet<[any, any[], boolean, string]> } = $props();

  const tasks = panel("tasks");
  // svelte-ignore state_referenced_locally
  let month = $state((chosen || today).slice(0, 7));
  $effect(() => { const m = chosen.slice(0, 7); untrack(() => { if (m) month = m; }); });
  // Months before what the screen has already: asked for when they are looked at.
  let older = $state<Record<string, any>>({}), failed = $state("");
  async function load(m: string) {
    failed = "";
    try { older[m] = (await view("plans", { month: m })).days; } catch (e) { if (m === month) failed = errorText(e); }
  }
  let old = $derived(month + "-01" < since);
  $effect(() => { const m = month, need = old; untrack(() => { if (need) load(m); else failed = ""; }); });
  $effect(() => onArrived((x) => { if (x.panel === "plans" || x.kind === "plan") untrack(() => { if (old) load(month); }); }));

  let weeks = $derived(weeksOf(month));
  let all = $derived(new Map<string, any>([...Object.values(older).flat().filter((d: any) => d.day < since), ...days].map((d: any) => [d.day, d])));
  let next = $derived(coming(repeats, today, weeks[0][0], weeks.at(-1)![6]));
  let due = $derived.by(() => {
    const out: Record<string, any[]> = {};
    for (const x of tasks.data?.tasks ?? []) if (x.due && !["done", "cancelled"].includes(x.status)) (out[x.due] ??= []).push(x);
    return out;
  });
  const items = (d: string) => (all.get(d)?.items ?? []) as any[];
  const open = (d: string) => items(d).filter((i) => !i.done).length + (next[d]?.length ?? 0);
  const title = (m: string) => new Date(m + "-01T00:00:00Z").toLocaleDateString(lang(), { month: "long", year: "numeric", timeZone: "UTC" });
  const weekday = (d: string) => new Date(d + "T00:00:00Z").toLocaleDateString(lang(), { weekday: "short", timeZone: "UTC" });
  const says = (d: string) => [new Date(d + "T00:00:00Z").toLocaleDateString(lang(), { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }),
    open(d) ? t("tasks.open", { n: open(d) }) : "", due[d] ? `${t("plans.due")}: ${due[d].length}` : ""].filter(Boolean).join(", ");
  function keys(e: KeyboardEvent) {  // the arrows go from day to day
    const step = ({ ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 } as Record<string, number>)[e.key];
    const at = (e.target as HTMLElement).dataset.day;
    if (!step || !at) return;
    e.preventDefault();
    const x = new Date(at + "T00:00:00Z"); x.setUTCDate(x.getUTCDate() + step);
    onChoose(x.toISOString().slice(0, 10));
    requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-day="${chosen}"]`)?.focus());
  }
</script>

<section class="month" aria-label={t("plans.calendar")}>
  <header>
    <button type="button" class="iconBtn" onclick={() => (month = monthShift(month, -1))} aria-label={t("plans.monthBefore")} title={t("plans.monthBefore")}>
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M15 5l-7 7 7 7" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
    <h2 aria-live="polite">{title(month)}</h2>
    <button type="button" class="iconBtn" onclick={() => (month = monthShift(month, 1))} aria-label={t("plans.monthAfter")} title={t("plans.monthAfter")}>
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M9 5l7 7-7 7" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
    {#if chosen !== today || month !== today.slice(0, 7)}<button type="button" class="pick" onclick={() => { month = today.slice(0, 7); onChoose(today); }}>{t("tasks.today")}</button>{/if}
  </header>
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
  <div class="grid" role="group" aria-label={title(month)} onkeydown={keys}>
    {#each weeks[0] as d (d)}<span class="name" aria-hidden="true">{weekday(d)}</span>{/each}
    {#each weeks.flat() as d (d)}
      <button type="button" class="cell" class:out={d.slice(0, 7) !== month} class:now={d === today} class:on={d === chosen} aria-pressed={d === chosen} aria-label={says(d)}
        data-day={d} onclick={() => onChoose(d)}>
        <span class="num">{Number(d.slice(8))}</span>
        <span class="dots">{#if open(d)}<i class="plan"></i>{:else if items(d).length}<i class="done"></i>{/if}{#if due[d]}<i class="task"></i>{/if}</span>
      </button>
    {/each}
  </div>
  {#if failed}<p class="muted small">{failed}</p>{/if}
</section>
{@render children(all.get(chosen), due[chosen] ?? [], chosen < since, failed)}

<style>
  .month { min-width: 0; }
  header { display: flex; align-items: center; gap: 0.3rem; margin-bottom: 0.4rem; flex-wrap: wrap; }
  h2 { margin: 0; font-size: 1.1rem; min-width: 9.5rem; text-align: center; }
  header .pick { margin-left: auto; }
  .grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 0.15rem; }
  .name { text-align: center; font-size: min(0.75rem, 3vw); color: var(--c-textMuted); padding: 0.2rem 0; overflow: hidden; }
  .cell { display: grid; justify-items: center; align-content: center; gap: 0.2rem; min-width: 0; min-height: 3rem; padding: 0.3rem 0; border: none; border-radius: var(--cornerL);
    background: none; color: var(--c-text); font: inherit; cursor: pointer; }
  .cell:hover { background: var(--c-primarySoft); }
  .cell.out .num { color: var(--c-textMuted); font-weight: 400; }
  .num { font-weight: 600; line-height: 1.2; font-variant-numeric: tabular-nums; }
  .cell.now .num { color: var(--c-primary); }
  .dots { display: flex; gap: 3px; height: 6px; }
  .dots i { width: 6px; height: 6px; border-radius: 50%; }
  .plan { background: var(--c-accent); }
  .done { box-shadow: inset 0 0 0 1px var(--c-textMuted); }
  .task { background: var(--c-warning); border-radius: 1px !important; }
  .cell.on { background: var(--c-primary); }
  .cell.on .num { color: var(--c-onPrimary); }
  .cell.on :is(.plan, .task) { background: var(--c-onPrimary); }
  .cell.on .done { box-shadow: inset 0 0 0 1px var(--c-onPrimary); }
  .cell:focus-visible { outline: 2px solid var(--c-primary); outline-offset: 1px; }
</style>
