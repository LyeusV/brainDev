<script lang="ts">
  // The user's own panel: one note of panels/ at a time (text.ts says how it is written), chosen with the buttons on top. A tick and a change go
  // through the waiting line like everywhere, so all of it works without a connection.
  import Head from "../../components/Head.svelte";
  import Waiting from "../../components/Waiting.svelte";
  import { panel } from "../../lib/load.svelte";
  import { t, lang } from "../../lib/i18n";
  import { go, nav } from "../../lib/nav.svelte";
  import { recall, remember } from "../../lib/settings.svelte";
  import { show } from "../../lib/toast.svelte";
  import { undoable } from "../../lib/undo";
  import { cells, currentRow, daysUntil, headingFor, lateBy, listLine, parse, rowsOn, shift, tableLine, weekdayOf, type Row, type Section } from "./text";
  import RowSheet, { type Form } from "./RowSheet.svelte";
  import Window from "./Window.svelte";

  const p = panel("panel"), TYPES = ["day", "week", "table", "calendar", "reminders"];
  let all = $derived((p.data?.panels ?? []).map((x: any) => ({ ...x, now: parse(x.text) })).sort((a: any, b: any) => a.now.order - b.now.order || a.name.localeCompare(b.name)));
  let one = $derived(all.find((x: any) => x.name === (nav.arg || recall("panelOpen"))) ?? all[0]);
  let kind = $derived(one ? (TYPES.includes(one.now.type) || one.now.type === "window" ? one.now.type : "other") : "");
  let readOnly = $derived(!!nav.status?.readOnly);
  const nameOf = (x: any) => x.now.title || x.name;
  function choose(x: any) { remember("panelOpen", x.name); making = false; go("panel", x.name); }

  // --- the time ---
  let clock = $state(new Date());
  $effect(() => { const timer = setInterval(() => { clock = new Date(); }, 20_000); return () => clearInterval(timer); });
  const two = (n: number) => String(n).padStart(2, "0");
  let today = $derived(`${clock.getFullYear()}-${two(clock.getMonth() + 1)}-${two(clock.getDate())}`), time = $derived(`${two(clock.getHours())}:${two(clock.getMinutes())}`);
  let day = $state("");  // "" is today, also when midnight passes
  let path = $derived(one?.path);
  $effect(() => { path; day = ""; askColumns = false; });  // another panel (also with the back button): today again
  let shown = $derived(day || today), weekday = $derived(weekdayOf(shown));
  let oldest = $derived(shift(today.slice(0, 8) + "01", -1).slice(0, 8) + "01");  // the server sends the ticks of three months
  let newest = $derived(shift(shift(shift(today.slice(0, 8) + "01", 31).slice(0, 8) + "01", 31).slice(0, 8) + "01", -1));
  const step = (n: number) => { const to = shift(shown, n); if (to >= oldest && to <= newest) day = to === today ? "" : to; };
  const longDays = $derived(t("pan.days.long").split(" ")), shortDays = $derived(t("pan.days.short").split(" "));
  const dateText = (d: string) => new Date(d + "T12:00:00").toLocaleDateString(lang() === "tr" ? "tr-TR" : "en-GB", { day: "numeric", month: "long", ...(d.slice(0, 4) === today.slice(0, 4) ? {} : { year: "numeric" }) });

  // --- what is shown ---
  let rows = $derived(one ? rowsOn(one.now.sections, weekday) : []);
  let current = $derived(shown === today ? currentRow(rows, time, rowsOn(one?.now.sections ?? [], (weekday + 6) % 7)) : -1);
  let sections = $derived((one?.now.sections ?? []) as Section[]);
  let byDay = $derived(sections.some((s) => s.days));
  let tables = $derived(sections.filter((s) => s.columns.length || s.rows.some((r) => r.cells)).filter((s) => !s.days || s.days.includes(weekday)));
  let dates = $derived(sections.flatMap((s) => s.rows).filter((r) => r.date).sort((a, b) => (a.date! + a.time! < b.date! + b.time! ? -1 : 1)));
  let coming = $derived(dates.filter((r) => r.date! >= today)), past = $derived(dates.filter((r) => r.date! < today).reverse());
  let undated = $derived(kind === "calendar" || kind === "reminders" ? sections.flatMap((s) => s.rows).filter((r) => r.text !== undefined && !r.date) : []);
  const isDone = (r: Row) => !!one?.done[r.date!]?.includes(r.key);
  let open = $derived(kind === "reminders" ? dates.filter((r) => !isDone(r)) : []), finished = $derived(kind === "reminders" ? dates.filter(isDone).reverse() : []);
  let ticked = $derived(new Set<string>(one?.done[shown] ?? []));
  let countable = $derived(kind === "day" ? rows.map((r) => r.key) : kind === "table" ? tables.flatMap((s) => s.rows.map((r) => r.key)) : []);
  /** The heads of a table, and empty ones for the cells its rows have beyond them. */
  const heads = (s: Section): string[] => Array.from({ length: Math.max(s.columns.length, ...s.rows.map((r) => r.cells?.length ?? 0)) }, (_, n) => s.columns[n] ?? "");
  const left = (d: string) => { const n = daysUntil(d, today); return n === 0 ? t("pan.isToday") : n === 1 ? t("pan.tomorrow") : t("pan.inDays", { n }); };

  // --- changes ---
  const dayOf = (r: Row) => (kind === "reminders" ? r.date! : shown);
  /** The clock of this device goes with it, so it is right without a connection too. */
  function tick(r: Row, on: boolean, at = "") {
    clock = new Date();
    const day = dayOf(r);
    p.send("tick", { name: one.name, day, key: r.key, on, ...(on ? { at: at || (day === today ? time : `${today} ${time}`) } : {}) }, `${r.key} · ${day}`);
  }
  const atOf = (r: Row): string => one?.at?.[dayOf(r)]?.[r.key] ?? "";
  let changing = $state("");  // whose time is being corrected
  function lateText(r: Row): string {
    const n = lateBy(r, dayOf(r), atOf(r));
    if (n === null) return "";
    const d = Math.floor(n / 1440), h = Math.floor(n / 60) % 24, m = n % 60;
    return t("pan.late", { n: [d && t("pan.late.d", { n: d }), h && t("pan.late.h", { n: h }), m && !d && t("pan.late.m", { n: m })].filter(Boolean).join(" ") });
  }
  const edit = (body: any, label: string) => p.send("edit", { path: one.path, ...body }, label);
  let sheet = $state.raw<{ start: Form; row?: Row; columns: string[]; head: string[]; heading: string } | null>(null);  // columns: the fields; head: the table's own head
  const empty: Form = { text: "", time: "", end: "", date: "", days: [], cells: [] };
  const fields = $derived<("time" | "date" | "days")[]>(kind === "calendar" || kind === "reminders" ? ["date", "time"] : kind === "table" ? ["days"] : ["time", "days"]);
  function openRow(r: Row, heading: string, columns: string[] = [], head: string[] = []) {
    if (readOnly) return;
    const days = sections.find((s) => s.heading === heading)?.days ?? [];
    sheet = { row: r, heading, columns, head, start: { ...empty, text: r.text ?? "", time: r.time ?? "", end: r.end ?? "", date: r.date ?? "", days: days.length === 7 ? [] : days, cells: columns.map((_, n) => r.cells?.[n] ?? "") } };
  }
  function addRow(section?: Section) {
    const columns = kind === "table" ? section?.columns.length ? section.columns : sections.find((s) => s.columns.length)?.columns ?? newColumns.split(",").map((x) => x.trim()).filter(Boolean) : [];
    if (kind === "table" && !columns.length) { askColumns = true; return; }
    const days = section ? section.days ?? [] : kind === "table" && byDay ? [weekday] : [];
    sheet = { heading: section?.heading ?? "", columns, head: columns, start: { ...empty, date: kind === "calendar" || kind === "reminders" ? today : "", days: days.length === 7 ? [] : days, cells: columns.map(() => "") } };
  }
  const which = ({ line, from, at, of }: Row) => ({ line, from, at, of });
  async function saveRow(f: Form): Promise<boolean> {
    const { row: r, start, columns, head: own } = sheet!, text = columns.length ? tableLine(f.cells) : listLine({ ...f, end: f.time ? f.end : "" });
    const label = columns.length ? f.cells.filter((x) => x.trim()).join(" · ") : text.slice(2), moved = f.days.join() !== start.days.join();
    if (r && !moved) {
      if (JSON.stringify(f) === JSON.stringify(start)) return true;
      const mark = columns.length ? "" : /^(\s*[-*+]\s+(?:\[[ xX]\]\s+)?)/.exec(r.line)![1], line = columns.length ? text : mark + text.slice(2);
      return !!(await edit({ do: "edit", ...which(r), text: line }, label));
    }
    const heading = moved || !r ? (f.days.join() === start.days.join() ? sheet!.heading : headingFor(sections, f.days, shortDays)) : sheet!.heading;
    const head = own.length ? { columns: `${tableLine(own)}\n|${own.map(() => "---|").join("")}` } : {};
    const out = await edit(r ? { do: "move", ...which(r), heading, text, ...head } : { do: "add", heading, text, ...head }, label);
    if (out) newColumns = "";
    return !!out;
  }
  /** false: not deleted. A row with more lines under it cannot be put back by one line: asked first. */
  function deleteRow(): boolean {
    const { row: r, heading, head } = sheet!;
    if (!r || r.more?.length && !confirm(t("pan.deleteSure"))) return false;
    const path = one.path, back = { path, do: "add", heading, text: r.line.trim(), ...(head.length ? { columns: `${tableLine(head)}\n|${head.map(() => "---|").join("")}` } : {}) };
    edit({ do: "edit", ...which(r), text: "" }, r.key).then((out) => { if (out && !r.more?.length) show(t("pan.deleted", { name: r.key }), "info", { label: t("undo"), run: async () => { await p.send("edit", back, r.key); } }); });
    return true;
  }
  async function trash() {
    const x = one;
    if (!confirm(t("pan.trashSure", { name: nameOf(x) }))) return;
    const out = await p.send("trash", { path: x.path, hash: x.hash }, nameOf(x));
    if (out) undoable(t("pan.trashed"), out, p.reload);
  }

  // --- a new panel ---
  let making = $state(false), newType = $state("day"), newName = $state(""), named = $state(false), newColumns = $state(""), askColumns = $state(false);
  async function create(e: Event) {
    e.preventDefault();
    const title = newName.trim();
    if (!title) return;
    const out = await p.send("create", { type: newType, title }, title);
    if (!out) return;
    making = false; newName = ""; named = false;
    const path = out.made?.path as string | undefined;
    if (path) choose({ name: path.slice(path.lastIndexOf("/") + 1, -3) });
  }
  const STEPS = [0, 5, 10, 15, 30, 60];
  let steps = $derived(one?.now.remind === null || one === undefined || STEPS.includes(one.now.remind) ? STEPS : [...STEPS, one.now.remind].sort((a, b) => a - b));
  const LIVE = ["day", "week", "calendar", "reminders"];
  let mayTell = $derived(!!nav.status?.panels.includes("notify"));
  const idOf = (r: Row): string => `${r.at}\n${r.from}\n${r.line}`;
</script>

{#snippet when(r: Row)}{@const at = atOf(r)}
  {#if at && changing === idOf(r)}<!-- svelte-ignore a11y_autofocus --><input class="at" type="time" autofocus value={at.slice(-5)} aria-label={t("pan.at")} onblur={() => (changing = "")}
      onkeydown={(e) => { if (e.key === "Enter" || e.key === "Escape") { if (e.key === "Escape") e.currentTarget.value = ""; e.currentTarget.blur(); } }}
      onchange={(e) => { const now = e.currentTarget.value; if (now && now !== at.slice(-5)) tick(r, true, at.slice(0, -5) + now); }} />
  {:else if at}<button class="at" disabled={readOnly} title={t("pan.at")} onclick={() => (changing = idOf(r))}>{at.length > 5 ? `${dateText(at.slice(0, 10))} ` : ""}{at.slice(-5)}{lateText(r) ? ` · ${lateText(r)}` : ""}</button>{/if}
{/snippet}
{#snippet line(r: Row & { heading?: string }, tickable: boolean, isNow = false, extra = "")}
  {@const on = tickable && (kind === "reminders" ? isDone(r) : ticked.has(r.key))}
  <li class:isNow>
    {#if tickable}<input class="tick" type="checkbox" checked={on} disabled={readOnly} aria-label={r.key} onchange={(e) => tick(r, (e.target as HTMLInputElement).checked)} />{/if}
    <button class="rowMain" disabled={readOnly} onclick={() => openRow(r, r.heading ?? "")}>
      <span class="time">{r.date ? dateText(r.date) : ""}{r.date && r.time ? " · " : ""}{r.time}{#if r.end}<span class="muted">-{r.end}</span>{/if}</span>
      <span class="what" class:done={on}>{r.text}{#each r.more ?? [] as m}<span class="more">{m}</span>{/each}</span>
      {#if isNow}<span class="tag ok">{t("pan.now")}</span>{/if}{#if extra}<span class="tag" class:warn={extra === t("pan.isToday") || extra === t("pan.tomorrow") || extra === t("pan.due")}>{extra}</span>{/if}
    </button>
    {#if on}{@render when(r)}{/if}
  </li>
{/snippet}
{#snippet plus(section?: Section)}
  {#if !readOnly}<button class="add" onclick={() => addRow(section)}>+ {t("pan.add")}</button>{/if}
{/snippet}

<Head title={t("panel.panel")} onRefresh={p.reload} />
<Waiting panels={["panel"]} />
{#if p.error}<div class="card">{p.error}</div>
{:else if !p.data}<p class="muted">{t("loading")}</p>
{:else}
  <div class="row wrap tabs">
    {#each all as x (x.path)}<button class="pick" class:on={x === one && !making} onclick={() => choose(x)}>{nameOf(x)}</button>{/each}
    {#if !readOnly}<button class="pick" class:on={making} onclick={() => (making = !making)}>+ {t("pan.new")}</button>{/if}
  </div>
  {#if making || !all.length}
    <form class="card make" onsubmit={create}>
      {#if !all.length}<p class="muted">{t("pan.none")}</p><p class="muted small">{t(mayTell ? "pan.none.tells" : nav.status?.mode === "server" ? "pan.remind.noNotify" : "pan.none.local")}</p>{/if}
      {#if !readOnly}
        <div class="types">{#each TYPES as x}<button type="button" class="type" class:on={newType === x} aria-pressed={newType === x} onclick={() => { newType = x; if (!named) newName = t("pan.type." + x); }}><strong>{t("pan.type." + x)}</strong><span class="muted small">{t("pan.about." + x)}</span></button>{/each}</div>
        <div class="row"><input type="text" class="grow" maxlength="80" placeholder={t("pan.name")} aria-label={t("pan.name")} bind:value={newName} oninput={() => (named = !!newName)} /><button class="btn" type="submit" disabled={!newName.trim()}>{t("pan.create")}</button></div>
      {/if}
    </form>
  {:else}
    <section class="card">
      <div class="row wrap top">
        <h2 class="grow">{nameOf(one)}</h2>
        {#if one.waits}<span class="muted small">{t("waiting.notSent")}</span>{/if}
      </div>
      {#if kind === "day" || (kind === "table" && byDay)}
        <div class="row dayNav">
          <button class="iconBtn" onclick={() => step(-1)} disabled={shown <= oldest} aria-label={t("pan.before")}>‹</button>
          <button class="which" onclick={() => (day = "")}><strong>{longDays[weekday]}</strong> <span class="muted">{dateText(shown)}{shown === today ? ` · ${t("pan.today")}` : ""}</span></button>
          <button class="iconBtn" onclick={() => step(1)} disabled={shown >= newest} aria-label={t("pan.after")}>›</button>
        </div>
      {/if}
      {#if countable.length}
        {@const n = countable.filter((k) => ticked.has(k)).length}
        <div class="bar" role="img" aria-label={t("pan.done", { n, m: countable.length })}><span style:width="{(100 * n) / countable.length}%"></span></div>
      {/if}

      {#if kind === "day"}
        <ul class="flow">{#each rows as r, n (idOf(r))}{@render line(r, true, n === current)}{:else}<li class="muted none">{t("pan.empty")}</li>{/each}</ul>
        {@render plus()}
      {:else if kind === "week"}
        <div class="week">{#each longDays as name, d}
          {@const of = rowsOn(sections, d)}
          <div class="dayCol" class:today={d === weekdayOf(today)} class:bare={!of.length}><h3>{name}{#if d === weekdayOf(today)} <span class="tag ok">{t("pan.today")}</span>{/if}</h3>
            <ul class="flow">{#each of as r, n (idOf(r))}{@render line(r, false, d === weekdayOf(today) && !!r.end && n === currentRow(of, time, rowsOn(sections, (d + 6) % 7)))}{/each}</ul></div>{/each}</div>
        {@render plus()}
      {:else if kind === "table"}
        {#each tables as s, i (i)}
          {#if s.title || (s.days && !byDay)}<h3>{s.title}</h3>{/if}
          <div class="tableWrap"><table><thead><tr><th class="box"></th>{#each heads(s) as c}<th>{c}</th>{/each}</tr></thead>
            <tbody>{#each s.rows.filter((r) => r.cells) as r (idOf(r))}<tr>
              <td class="box"><input class="tick" type="checkbox" checked={ticked.has(r.key)} disabled={readOnly} aria-label={r.key} onchange={(e) => tick(r, (e.target as HTMLInputElement).checked)} />{#if ticked.has(r.key)}{@render when(r)}{/if}</td>
              {#each heads(s) as _, n}<td onclick={() => openRow(r, s.heading, heads(s), s.columns)} class:done={ticked.has(r.key) && !n}>{#if n}{r.cells![n] ?? ""}{:else}<button class="cell" disabled={readOnly}>{r.cells![n] ?? ""}</button>{/if}</td>{/each}</tr>{/each}</tbody></table></div>
          {@render plus(s)}
        {:else}<p class="muted none">{t(byDay ? "pan.empty" : "pan.emptyAll")}</p>
          {#if askColumns || !sections.some((s) => s.columns.length)}{#if !readOnly}<label class="ask"><span class="muted small">{t("pan.columns")}</span><input type="text" bind:value={newColumns} maxlength="300" /></label>{/if}{/if}
          {#if newColumns.trim() || sections.some((s) => s.columns.length)}{@render plus()}{/if}
        {/each}
        {#if tables.length && !tables.some((s) => s.days) && byDay}{@render plus()}{/if}
        {#if tables.length && askColumns}<label class="ask"><span class="muted small">{t("pan.columns")}</span><input type="text" bind:value={newColumns} maxlength="300" /></label>{/if}
      {:else if kind === "calendar"}
        <ul class="flow dates">{#each coming as r (idOf(r))}{@render line(r, false, false, left(r.date!))}{:else}<li class="muted none">{t("pan.emptyAll")}</li>{/each}</ul>
        {@render plus()}
        {#if undated.length}<h3>{t("pan.undated")}</h3><ul class="flow dates">{#each undated as r (idOf(r))}{@render line(r, false)}{/each}</ul>{/if}
        {#if past.length}<details><summary>{t("pan.past", { n: past.length })}</summary><ul class="flow dates">{#each past as r (idOf(r))}{@render line(r, false)}{/each}</ul></details>{/if}
      {:else if kind === "reminders"}
        {#if !mayTell}<p class="ask small">{t("pan.noTell")} <button class="link" onclick={() => go("settings")}>{t("panel.settings")}</button></p>{/if}
        <ul class="flow dates">{#each open as r (idOf(r))}{@render line(r, true, false, r.date! < today || r.date === today && !!r.time && r.time <= time ? t("pan.due") : left(r.date!))}{:else}<li class="muted none">{t("pan.noReminders")}</li>{/each}</ul>
        {@render plus()}
        {#if undated.length}<h3>{t("pan.undated")}</h3><ul class="flow dates">{#each undated as r (idOf(r))}{@render line(r, false)}{/each}</ul>{/if}
        {#if finished.length}<details><summary>{t("pan.finished", { n: finished.length })}</summary><ul class="flow dates">{#each finished as r (idOf(r))}{@render line(r, true)}{/each}</ul></details>{/if}
      {:else if kind === "window"}
        {#if !one.window.allowed}<div class="ask row wrap"><span class="grow">{t("pan.reads", { n: one.window.reads.join(", ") })}</span>
          <button class="btn small" disabled={readOnly} onclick={() => p.send("allow", { path: one.path, reads: one.window.reads }, nameOf(one))}>{t("pan.allow")}</button></div>{/if}
        <Window path={one.path} version={one.hash} notes={one.window.notes} {today} />
      {:else}<p class="muted">{t("pan.other", { type: one.now.type || "-" })}</p>{/if}

      <details class="foot"><summary class="small">{t("pan.more")}</summary>
        <div class="row wrap">
          {#if LIVE.includes(kind)}
            <label class="row small">{t("pan.remind")}
              <select disabled={readOnly} value={one.now.remind === null ? (kind === "reminders" ? "0" : "") : String(one.now.remind)} onchange={(e) => edit({ do: "front", key: "remind", value: (e.target as HTMLSelectElement).value }, `${nameOf(one)} · ${t("pan.remind")}`)}>
                {#if kind !== "reminders"}<option value="">{t("pan.remind.off")}</option>{/if}{#each steps as n}<option value={String(n)}>{n ? t("pan.remind.n", { n }) : t("pan.remind.0")}</option>{/each}</select></label>{/if}
          <button class="btn ghost small" onclick={() => go("notes", one.path)}>{t("pan.openNote")}</button>
          {#if kind === "window" && one.window.allowed && one.window.reads.length}<button class="btn ghost small" disabled={readOnly} onclick={() => p.send("allow", { path: one.path, reads: [] }, nameOf(one))}>{t("pan.disallow")}</button>{/if}
          {#if !readOnly}<button class="btn danger small" onclick={trash}>{t("pan.trash")}</button>{/if}
        </div>
        {#if one.now.remind !== null}<p class="muted small">{t(mayTell ? "pan.remind.help" : "pan.remind.noNotify")}</p>{/if}
      </details>
    </section>
  {/if}
{/if}
{#if sheet}<RowSheet start={sheet.start} isNew={!sheet.row} {fields} columns={sheet.columns} onSave={saveRow} onDelete={deleteRow} onClose={() => (sheet = null)} />{/if}

<style>
  .tabs { margin-bottom: 1rem; gap: 0.5rem; }
  .tabs .pick { padding: 0.4rem 0.9rem; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  h2 { margin: 0 0 0.3rem; font-size: 1.15rem; overflow-wrap: anywhere; }
  .make { display: grid; gap: 1rem; }
  .make p { margin: 0; }
  .types { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(13rem, 100%), 1fr)); gap: 0.6rem; }
  .type { display: grid; gap: 0.2rem; text-align: left; align-content: start; padding: 0.7rem 0.8rem; border-radius: var(--cornerL); border: 1px solid var(--c-divider); background: none; cursor: pointer; }
  .type.on { border-color: var(--c-primary); background: var(--c-primarySoft); }
  .dayNav { margin: 0.4rem 0 0.2rem; }
  .dayNav .iconBtn { font-size: 1.5rem; line-height: 1; min-width: 2.6rem; min-height: 2.6rem; }
  .dayNav .iconBtn:disabled { opacity: 0.35; }
  .which { flex: 1; background: none; border: none; cursor: pointer; padding: 0.4rem; }
  .flow { list-style: none; margin: 0.6rem 0 0; padding: 0; }
  .flow li { display: flex; gap: 0.7rem; align-items: flex-start; border-bottom: 1px solid var(--c-divider); padding: 0 0.4rem; border-radius: var(--cornerS); }
  .flow li:last-child { border-bottom: none; }
  .flow li > .tick { margin-top: 0.72rem; }
  .isNow { background: var(--c-primarySoft); }
  .none { padding: 0.8rem 0.4rem !important; }
  .rowMain { flex: 1; min-width: 0; display: flex; gap: 0.7rem; align-items: baseline; text-align: left; background: none; border: none; padding: 0.65rem 0; cursor: pointer; }
  .rowMain:disabled { cursor: default; }
  .time { flex: 0 0 auto; min-width: 3.2rem; font-variant-numeric: tabular-nums; font-weight: 600; }
  .time:empty { display: none; }
  .what { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .more { display: block; font-size: 0.84rem; color: var(--c-textMuted); }
  .at { flex: 0 0 auto; align-self: center; background: none; border: none; padding: 0.35rem 0.1rem; font-size: 0.8rem; color: var(--c-textMuted); font-variant-numeric: tabular-nums; cursor: pointer; }
  input.at { border: 1px solid var(--c-border); border-radius: var(--cornerS); width: auto; padding: 0.2rem 0.4rem; }
  .flow li { flex-wrap: wrap; } .flow li > .at { flex: 1 0 calc(100% - 2.1rem); margin: -0.45rem 0 0.35rem 2.1rem; padding: 0; text-align: left; } .flow li > input.at { flex: 0 0 auto; padding: 0.2rem 0.4rem; } .box .at { display: block; min-width: 2.9rem; max-width: 5.5rem; overflow-wrap: normal; text-align: left; line-height: 1.25; padding: 0.2rem 0 0; }
  .link { background: none; border: none; padding: 0; color: var(--c-primaryText); text-decoration: underline; cursor: pointer; }
  .add { background: none; border: none; cursor: pointer; color: var(--c-primaryText); padding: 0.7rem 0.4rem; font-weight: 500; }
  .week { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(13rem, 100%), 1fr)); gap: 0.8rem; margin-top: 0.8rem; }
  .dayCol { border: 1px solid var(--c-divider); border-radius: var(--cornerL); padding: 0.6rem 0.6rem 0.3rem; min-width: 0; }
  .dayCol.today { border-color: var(--c-primary); }
  .dayCol.bare { opacity: 0.65; }
  .dayCol h3 { margin: 0; }
  .dayCol .rowMain, .dates .rowMain { flex-wrap: wrap; gap: 0.1rem 0.6rem; padding: 0.45rem 0; }
  .dayCol .time, .dates .time { flex-basis: 100%; font-size: 0.88rem; }
  @media (max-width: 620px) { .dayCol.today { order: -1; } }
  .box { width: 2.2rem; }
  td { cursor: pointer; overflow-wrap: anywhere; }
  .cell { background: none; border: none; padding: 0; text-align: left; cursor: pointer; }
  .cell:disabled { color: inherit; }
  .ask { display: grid; gap: 0.3rem; margin: 0.6rem 0; }
  .ask.row { display: flex; padding: 0.7rem 0.9rem; border-radius: var(--cornerL); background: var(--c-primarySoft); }
  .foot { margin-top: 0.8rem; }
  .foot .row { gap: 0.7rem; margin-top: 0.6rem; }
  .foot select { width: auto; padding: 0.3rem 0.6rem; }
  .bar { margin: 0.3rem 0 0; }
</style>
