<script lang="ts">
  // One routine: a sheet on the right (PC) or the whole page (phone). approve: saving switches it on too.
  import { onMount, untrack } from "svelte";
  import { t } from "../../lib/i18n";
  import { backCloses } from "../../lib/nav.svelte";
  import { lookup, type Machine } from "../agent/live.svelte";
  import { commandsOf, keyOf, pickTool, WEB, type Def } from "./routine";

  let { start, computer: at, isNew, approve, readOnly, machines, taken, onSave, onDelete, onClose }: { start: Def; computer: string; isNew: boolean; approve: boolean; readOnly: boolean; machines: Machine[]; taken: string[];
    onSave: (r: Def, computer: string, on: boolean) => Promise<boolean>; onDelete: () => void; onClose: () => void } = $props();
  // svelte-ignore state_referenced_locally
  let f = $state<Def>({ ...start }), computer = $state(at), typed = $state(start.commands.join("\n")), busy = $state(false), first: HTMLElement | undefined = $state();
  let m = $derived(machines.find((x) => x.name === computer)), who = $derived(m?.agents.find((a) => a.id === f.agent) ?? (f.agent ? undefined : m?.agents[0]));
  $effect(() => { if (!f.agent && who) f.agent = who.id; });
  let models = $derived(who?.models ?? []), efforts = $derived(models.find((x) => x.id === f.model)?.efforts ?? who?.efforts ?? []);
  let commands = $derived(commandsOf(typed)), full = $derived(!!f.name.trim() && !!f.text.trim() && /^\d\d:\d\d$/.test(f.time) && !!f.agent && commands !== null);
  const names = $derived(t("rou.dayNames").split(" "));
  const flip = (d: number) => { f.days = f.days.includes(d) ? f.days.filter((x) => x !== d) : [...f.days, d].sort(); };

  // What is connected to this agent there: asked once for each agent and folder.
  type Server = { name: string; ok: boolean; tools: string[] };
  let servers = $state.raw<Server[] | null>(null), asking = $state(false);
  // One text: the machines come anew every few seconds, and the same place is not asked again.
  let where = $derived.by(() => { const cwd = f.folder || (m?.folders[0]?.path ?? ""); return m?.online && who && cwd ? JSON.stringify([m.id, { agent: who.id, cwd }]) : ""; });
  $effect(() => {
    const [id, place] = where ? JSON.parse(where) : ["", null];
    servers = null;
    if (!place) return;
    let on = true;
    asking = true;
    untrack(() => lookup(id, { ...place, what: "servers" }, () => on).then((x) => { if (on) servers = x?.servers ?? null; }).catch(() => {}).finally(() => { if (on) asking = false; }));
    return () => { on = false; };
  });
  // Chosen before and not there now (the computer is off, the server is gone): shown, so it can be taken away.
  let shown = $derived([...(servers ?? []), ...[...new Set(f.may.filter((x) => x !== WEB).map((x) => x.split("/")[0]))].filter((n) => !servers?.some((s) => s.name === n)).map((name) => ({ name, ok: true, tools: f.may.filter((x) => x.startsWith(name + "/")).map((x) => x.slice(name.length + 1)) }))]);
  const part = (s: Server) => f.may.filter((x) => x.startsWith(s.name + "/")).length;

  // svelte-ignore state_referenced_locally
  const was = JSON.stringify([f, computer, typed]);
  let dirty = $derived(JSON.stringify([f, computer, typed]) !== was);
  async function save(e: Event) {
    e.preventDefault();
    if (busy || !full || readOnly) return;
    busy = true;
    try {
      const r = $state.snapshot(f) as Def;
      if (await onSave({ ...r, key: r.key || keyOf(r.name, taken), name: r.name.replace(/\s+/g, " ").trim(), text: r.text.trim(), days: r.days.length === 7 ? [] : r.days, commands: f.agent === "claude" ? commands! : [] }, computer, approve)) onClose();
    } finally { busy = false; }
  }
  function close(): boolean {
    if (!busy && dirty && !confirm(t("taskSheet.discard"))) return false;
    onClose();
    return true;
  }
  backCloses(() => true, close);
  onMount(() => { document.body.classList.add("modalOpen"); if (isNew) first?.focus(); return () => document.body.classList.remove("modalOpen"); });
</script>

<svelte:window onkeydown={(e) => { if (e.key === "Escape") { e.preventDefault(); close(); } }} />
<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="backdrop" onpointerdown={(e) => { if (e.target === e.currentTarget) close(); }}>
  <div class="sheet" role="dialog" aria-modal="true" aria-label={t(isNew ? "rou.new" : "rou.edit")}><form onsubmit={save}>
    <header class="row">
      <button type="button" class="iconBtn" onclick={close} aria-label={t("close")}><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>
      <strong class="grow">{t(isNew ? "rou.new" : "rou.edit")}</strong>
      {#if !readOnly}<button class="btn" type="submit" disabled={busy || !full}>{t(approve ? "rou.saveOn" : "save")}</button>{/if}
    </header>
    <fieldset disabled={readOnly}>
      <label><span>{t("rou.name")}</span><input type="text" bind:this={first} bind:value={f.name} maxlength="80" /></label>
      <label><span>{t("rou.text")}</span><textarea rows="6" bind:value={f.text} maxlength="8000" placeholder={t("rou.textHint")}></textarea></label>
      <div class="field"><span>{t("rou.days")}</span><div class="picks">
        <button type="button" class="pick" class:on={!f.days.length || f.days.length === 7} aria-pressed={!f.days.length} onclick={() => (f.days = [])}>{t("rou.every")}</button>
        {#each names as d, n}<button type="button" class="pick" class:on={f.days.includes(n) && f.days.length < 7} aria-pressed={f.days.includes(n)} onclick={() => flip(n)}>{d}</button>{/each}</div></div>
      <div class="grid">
        <label><span>{t("rou.time")}</span><input type="time" bind:value={f.time} required /></label>
        <label><span>{t("rou.machine")}</span><select bind:value={computer}>{#if !m}<option value={computer}>{computer}</option>{/if}{#each machines as x (x.id)}<option value={x.name}>{x.name}{x.online ? "" : ` (${t("agent.off")})`}</option>{/each}</select></label>
        <label><span>{t("agent.agent")}</span><select value={f.agent} onchange={(e) => { f.agent = e.currentTarget.value; f.model = f.effort = ""; f.may = f.may.filter((x) => x === WEB); }}>{#if f.agent && !who}<option value={f.agent}>{f.agent}</option>{/if}{#each m?.agents ?? [] as a (a.id)}<option value={a.id}>{a.name}</option>{/each}</select></label>
        <label><span>{t("agent.model")}</span><select bind:value={f.model}><option value="">{t("agent.own")}{who?.own ? ` (${who.own})` : ""}</option>{#if f.model && !models.some((x) => x.id === f.model)}<option value={f.model}>{f.model}</option>{/if}{#each models as x (x.id)}<option value={x.id}>{x.name}</option>{/each}</select></label>
        <label><span>{t("agent.effort")}</span><select bind:value={f.effort}><option value="">{t("agent.own")}</option>{#if f.effort && !efforts.includes(f.effort)}<option value={f.effort}>{f.effort}</option>{/if}{#each efforts as x}<option value={x}>{x}</option>{/each}</select></label>
        <label><span>{t("agent.folder")}</span><select bind:value={f.folder}>{#if f.folder && !m?.folders.some((x) => x.path === f.folder)}<option value={f.folder}>{f.folder}</option>{/if}{#each m?.folders ?? [] as x, n (x.path)}<option value={n ? x.path : ""}>{x.name}</option>{/each}</select></label>
        <label><span>{t("rou.writes")}</span><select value={f.writes ? "yes" : ""} onchange={(e) => { f.writes = !!e.currentTarget.value; }}><option value="">{t("rou.reads")}</option><option value="yes">{t("rou.writesToo")}</option></select></label>
      </div>
      <div class="field"><span>{t("rou.may")}</span><p class="small muted">{t("rou.mayNote")}</p>
        <label class="check"><input type="checkbox" checked={f.may.includes(WEB)} onchange={() => { f.may = f.may.includes(WEB) ? f.may.filter((x) => x !== WEB) : [WEB, ...f.may]; }} /> {t("rou.web")}</label>
        {#each shown as s (s.name)}
          <div><label class="check"><input type="checkbox" checked={f.may.includes(s.name)} indeterminate={part(s) > 0} disabled={!s.ok && !f.may.includes(s.name)} onchange={() => { f.may = pickTool(f.may, s.name, "", s.tools); }} /> {s.name}{#if !s.ok}<span class="small muted">{t("rou.noAccess")}</span>{/if}</label>
            {#if s.tools.length}<details><summary class="small">{part(s) ? `${part(s)}/` : ""}{t("rou.tools", { n: s.tools.length })}</summary>
              {#each s.tools as x (x)}<label class="check small"><input type="checkbox" checked={f.may.includes(s.name) || f.may.includes(`${s.name}/${x}`)} onchange={() => { f.may = pickTool(f.may, s.name, x, s.tools); }} /> {x}</label>{/each}</details>{/if}</div>
        {/each}
        {#if m && !m.online}<p class="small muted">{t("rou.serversOff")}</p>{:else if asking}<p class="small muted">{t("rou.loading")}</p>{:else if servers && !servers.length}<p class="small muted">{t("rou.noServers")}</p>{/if}
      </div>
      {#if f.agent === "claude"}<label><span>{t("rou.commands")}</span><textarea rows="2" class="code" bind:value={typed} spellcheck="false" autocapitalize="off"></textarea>
        <span class="small muted">{t(commands === null ? "rou.badCommand" : "rou.commandsNote")}</span></label>{/if}
    </fieldset>
    {#if !isNew && !readOnly}<button type="button" class="btn danger small" onclick={onDelete}>{t("rou.delete")}</button>{/if}
  </form></div>
</div>

<style>
  .backdrop { position: fixed; inset: 0; z-index: 60; background: color-mix(in srgb, #000 45%, transparent); display: flex; justify-content: flex-end; }
  .sheet { width: min(36rem, 100%); height: 100%; overflow-y: auto; overscroll-behavior: contain; background: var(--c-bg); padding: 0 1.1rem calc(1rem + env(safe-area-inset-bottom)); }
  header { position: sticky; top: 0; z-index: 1; background: var(--c-bg); padding: calc(0.7rem + env(safe-area-inset-top)) 0 0.6rem; display: flex; align-items: center; gap: 0.5rem; }
  form, fieldset { display: flex; flex-direction: column; gap: 1rem; min-width: 0; } fieldset { border: 0; margin: 0; padding: 0; }
  label, .field { display: grid; gap: 0.3rem; min-width: 0; } .field p { margin: 0; }
  label > span:first-child, .field > span { font-size: 0.85rem; color: var(--c-textMuted); }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(12rem, 100%), 1fr)); gap: 0.8rem; }
  .picks { display: flex; flex-wrap: wrap; gap: 0.35rem; } .pick { padding: 0.4rem 0.75rem; }
  input[type="time"] { width: 100%; padding: 0.6rem 0.8rem; border-radius: var(--corner); border: 1px solid var(--c-border); background: var(--c-bg); color: var(--c-text); color-scheme: dark light; }
  textarea { line-height: 1.5; } .code { font-family: var(--font-mono, monospace); font-size: 0.88rem; }
  .check { display: flex; align-items: center; gap: 0.6rem; min-height: 2.2rem; overflow-wrap: anywhere; } .check input { flex: 0 0 auto; }
  details { margin-left: 1.9rem; } summary { cursor: pointer; padding: 0.2rem 0; color: var(--c-textMuted); }
  .danger { align-self: flex-start; }
</style>
