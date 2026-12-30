<script lang="ts">
  // Work an agent begins by itself: the notes of routines/ beside what each computer does by them. The switch and the form send a signed
  // order with the whole routine (runtime/agent/routines.py): only that lets a computer work.
  import { onMount } from "svelte";
  import { errorText, t, when } from "../../lib/i18n";
  import { panel } from "../../lib/load.svelte";
  import { go, nav } from "../../lib/nav.svelte";
  import { show } from "../../lib/toast.svelte";
  import { undoable } from "../../lib/undo";
  import { follow, leave, live, onVisible, order, takeBack, type Machine } from "../agent/live.svelte";
  import { defOf, fresh, same, type Def, type Note, type There } from "./routine";
  import Sheet from "./Sheet.svelte";

  const p = panel("routines");
  onMount(() => { document.addEventListener("visibilitychange", onVisible); return () => { document.removeEventListener("visibilitychange", onVisible); leave(); }; });
  $effect(() => { if (!nav.offline) follow(""); });

  type Row = { key: string; note?: Note; r: Def; m?: Machine; there?: There; computer: string };
  let readOnly = $derived(!!nav.status?.readOnly), machines = $derived(live.machines.filter((m) => m.approved));
  const has = (m: Machine | undefined, key: string): There | undefined => (m as any)?.routines?.find((x: There) => x.key === key);
  const of = (n: Note): Machine | undefined => (n.computer ? live.machines.find((m) => m.name === n.computer) : live.machines.find((m) => has(m, n.key)) ?? machines[0] ?? live.machines[0]);
  let rows = $derived.by(() => {
    const notes: Row[] = ((p.data?.routines ?? []) as Note[]).map((n) => { const m = of(n); return { key: n.key, note: n, r: n, m, there: has(m, n.key), computer: n.computer || (m?.name ?? "") }; });
    // One a computer still does although its note is gone, or names another computer now: never hidden.
    const lost: Row[] = p.data ? live.machines.flatMap((m) => (((m as any).routines ?? []) as There[]).filter((x) => x.on && !notes.some((n) => n.key === x.key && n.m === m)).map((x) => ({ key: x.key, r: x, m, there: x, computer: m.name }))) : [];
    return [...notes, ...lost];
  });
  /** Orders about it that its computer has not answered. */
  const sent = (x: Row) => [...(x.m?.orders ?? []), ...live.out.filter((o) => o.machine === x.m?.id)].filter((o) => o.kind.startsWith("routine") && o.text === x.key);
  const nameOf = (x: Row) => { const a = x.m?.agents.find((y) => y.id === x.r.agent); return [a?.name ?? ({ claude: "Claude", codex: "Codex", agy: "Antigravity" } as Record<string, string>)[x.r.agent], a?.models?.find((y) => y.id === x.r.model)?.name ?? x.r.model].filter(Boolean).join(" "); };
  const names = $derived(t("rou.dayNames").split(" "));
  const daysOf = (d: number[]) => (!d.length ? t("rou.every") : d.join() === "0,1,2,3,4" ? t("rou.workdays") : d.map((x) => names[x]).join(", "));
  const session = (x: Row) => x.m?.sessions.find((s) => s.id === x.there?.last?.session);
  const works = (x: Row) => ["running", "asks"].includes(session(x)?.state ?? "");

  let sheet = $state<{ r: Def; computer: string; isNew: boolean; approve: boolean } | null>(null);
  const open = (x: Row, approve = false) => { sheet = { r: $state.snapshot(defOf(x.r)) as Def, computer: x.computer, isNew: false, approve }; };
  const lets = (x: Row): boolean => {
    if (x.m?.approved) return true;
    show(t(x.m ? "agent.notApproved" : "rou.noMachine", { name: x.computer }), "error");
    return false;
  };
  const give = async (x: Row, kind: string, more = {}) => { try { await order(x.m!.id, kind, { text: x.key, ...more }); } catch (e) { show(errorText(e), "error"); } };
  function flip(x: Row, on: boolean) {
    if (!lets(x)) return;
    if (!on) give(x, "routineOff");
    else if (!x.note || x.note.bad || !x.there || !same(x.r, x.there)) open(x, true);  // never seen here, or changed by somebody: first the user reads it
    else give(x, "routine", { routine: defOf(x.r) });
  }
  function now(x: Row) {
    if (!lets(x)) return;
    if (!x.there || x.note?.bad || !same(x.r, x.there)) open(x);
    else give(x, "routineNow", { routine: defOf(x.r) });
  }
  async function save(r: Def, computer: string, on: boolean): Promise<boolean> {
    const isNew = !!sheet?.isNew, was = rows.filter((x) => x.key === r.key), m = live.machines.find((x) => x.name === computer);
    if (!(await p.send("save", { routine: r, computer, ...(isNew ? { new: true } : { was: sheet?.r }) }, r.name))) return false;
    for (const x of was) if (x.there?.on && x.m && x.m !== m && x.m.approved) await give(x, "routineOff", { gone: true });
    const x: Row = { key: r.key, r, m, computer };
    if ((on || was.some((y) => y.there?.on)) && lets(x)) await give(x, "routine", { routine: r });
    return true;
  }
  async function remove(key: string) {
    const all = rows.filter((x) => x.key === key), name = all[0]?.r.name ?? key;
    sheet = null;
    for (const x of all) if (x.there && x.m?.approved) await give(x, "routineOff", { gone: true });
    const out = all.some((x) => x.note) ? await p.send("delete", { key }, name) : null;
    if (out) undoable(t("rou.deleted"), out, p.reload);
  }
</script>

<div class="page">
  <div class="head"><h1>{t("panel.routines")}</h1><span class="grow"></span>
    {#if !readOnly && machines.length}<button class="btn" onclick={() => (sheet = { r: fresh(), computer: (machines.find((m) => m.online) ?? machines[0]).name, isNew: true, approve: true })}>{t("rou.new")}</button>{/if}</div>
  {#if p.error}<div class="card">{p.error}</div>{/if}
  {#if live.known && !live.machines.length}<div class="card"><p>{t("rou.none")}</p><button class="btn small ghost" onclick={() => go("agent")}>{t("panel.agent")}</button></div>
  {:else if live.known && !machines.length}<div class="card"><p>{t("agent.notApproved", { name: live.machines[0].name })}</p><button class="btn small ghost" onclick={() => go("settings")}>{t("agent.toDevices")}</button></div>
  {:else if p.data && !rows.length}<p class="muted">{t("rou.empty")}</p>{/if}
  {#if !p.data && !p.error}<p class="muted">{t("loading")}</p>{/if}

  <ul class="all">
    {#each rows as x (x.key + (x.m?.id ?? ""))}
      {@const wait = sent(x)}
      {@const refused = wait.find((o) => o.refused)}
      {@const moving = [...wait].reverse().find((o) => !o.refused && o.kind !== "routineNow")}
      {@const on = moving ? moving.kind === "routine" : !!x.there?.on}
      {@const last = session(x)}
      <li class="card one" class:off={!on}>
        <div class="row top">
          <button class="what" onclick={() => open(x)}><strong>{x.r.name}</strong>
            <span class="muted small">{daysOf(x.r.days)} {x.r.time} · {nameOf(x)}{live.machines.length > 1 || x.computer && !x.m ? ` · ${x.computer}` : ""}</span></button>
          {#if x.m?.approved && !readOnly}<button class="iconBtn" title={t("rou.now")} aria-label={`${t("rou.now")}: ${x.r.name}`} disabled={works(x) || wait.some((o) => o.kind === "routineNow" && !o.refused)} onclick={() => now(x)}><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M8 5l11 7-11 7z" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linejoin="round"/></svg></button>{/if}
          <button class="switch" role="switch" aria-checked={on} aria-label={`${x.r.name}: ${t(on ? "rou.on" : "rou.off")}`} title={t(on ? "rou.on" : "rou.off")} disabled={readOnly} onclick={() => flip(x, !on)}><i></i></button>
        </div>
        {#if refused}<p class="small warn">{t("rou.refused", { e: t("error." + refused.refused) })} <button class="link" onclick={() => takeBack("", { id: refused.id, where: "server" })}>{t("close")}</button></p>{/if}
        {#if x.note?.bad}<p class="small warn">{t("rou.bad")}</p>
        {:else if !x.note}<p class="small warn">{t("rou.gone")}</p>
        {:else if x.there?.on && !moving && !same(x.r, x.there)}<p class="small warn">{t("rou.changed")} <button class="link" onclick={() => open(x, true)}>{t("rou.look")}</button></p>
        {:else if !x.there && !moving && x.m}<p class="small warn">{t("rou.draft")} <button class="link" onclick={() => open(x, true)}>{t("rou.look")}</button></p>{/if}
        {#if x.there?.why}<p class="small warn">{t("rou.why." + x.there.why)}</p>{/if}
        {#if wait.some((o) => !o.refused) && x.m && (!x.m.online || nav.offline) || x.note?.waits}<p class="small muted">{t("rou.waits")}</p>{/if}
        {#if live.known && !x.m && x.computer}<p class="small muted">{t("rou.noMachine", { name: x.computer })}</p>{/if}
        {#if x.there?.skipped && x.there.skipped.at > (x.there.last?.at ?? 0)}<p class="small muted">{t("rou.skipped." + x.there.skipped.why, { at: when(x.there.skipped.at) })}</p>{/if}
        {#if works(x)}<p class="small"><button class="link" onclick={() => go("agent", last!.id)}>{t("rou.running")}</button></p>
        {:else if last}<p class="small"><button class="link" onclick={() => go("agent", last.id)}>{t("rou.last", { at: when(x.there!.last!.at) })}</button>{#if last.state === "failed"} <span class="tag error">{t("agent.state.failed")}</span>{/if}</p>
        {:else if x.there}<p class="small muted">{x.there.last ? t("rou.last", { at: when(x.there.last.at) }) : t("rou.never")}</p>{/if}
      </li>
    {/each}
  </ul>
</div>

{#if sheet}
  <Sheet start={sheet.r} computer={sheet.computer} isNew={sheet.isNew} approve={sheet.approve} {readOnly} {machines} taken={rows.map((x) => x.key)} onSave={save} onDelete={() => remove(sheet!.r.key)} onClose={() => (sheet = null)} />
{/if}

<style>
  .page { max-width: 52rem; margin: 0 auto; }
  .head { display: flex; align-items: center; gap: 0.7rem; margin-bottom: 1rem; }
  .all { list-style: none; margin: 0; padding: 0; display: grid; gap: 0.7rem; }
  .one { padding: 0.8rem 1rem; margin: 0; display: grid; gap: 0.35rem; min-width: 0; } .one p, .card > p:first-child { margin-top: 0; } .one p { margin: 0; }
  .top { display: flex; align-items: center; gap: 0.6rem; }
  .what { flex: 1; min-width: 0; display: grid; gap: 0.1rem; text-align: left; background: none; border: none; padding: 0; font: inherit; color: var(--c-text); cursor: pointer; overflow-wrap: anywhere; }
  .what:hover strong { color: var(--c-primary); }
  .off .what strong { color: var(--c-textMuted); }
  .link { background: none; border: none; color: var(--c-primaryText); cursor: pointer; padding: 0.1rem 0; font: inherit; text-decoration: underline; }
  .warn { color: var(--c-text); background: color-mix(in srgb, var(--c-warning) 16%, transparent); border-radius: var(--cornerS); padding: 0.35rem 0.6rem; }
  .switch { flex: 0 0 auto; width: 2.9rem; height: 1.7rem; border-radius: var(--cornerRound); border: 1px solid var(--c-border); background: var(--c-bg); padding: 0; position: relative; cursor: pointer; transition: background 0.15s; }
  .switch i { position: absolute; top: 3px; left: 3px; width: calc(1.7rem - 8px); height: calc(1.7rem - 8px); border-radius: 50%; background: var(--c-textMuted); transition: transform 0.15s; }
  .switch[aria-checked="true"] { background: var(--c-primary); border-color: var(--c-primary); }
  .switch[aria-checked="true"] i { transform: translateX(1.2rem); background: var(--c-onPrimary); }
  @media (pointer: coarse) { .switch::after { content: ""; position: absolute; inset: -9px -4px; } }
</style>
