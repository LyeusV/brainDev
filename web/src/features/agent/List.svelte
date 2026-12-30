<script lang="ts">
  // The sessions of all computers: beside the chat, over it on a phone, or as a screen of its own there.
  import { get, ours, set } from "../../lib/browser";
  import { api } from "../../lib/api";
  import { t, when } from "../../lib/i18n";
  import { nav } from "../../lib/nav.svelte";
  import { live, type Machine, type Session } from "./live.svelte";
  import { busy, byProject, found, isNew, works } from "./sessions";
  let { current, begun, pick, nameOf }: { current: string; begun: any[]; pick: (id: string) => void; nameOf: (m: Machine | undefined, id: string | undefined) => string } = $props();
  const SEEN = ours("agentSeen");
  function load(): { from: number; at: Record<string, number> } { try { const x = JSON.parse(get(SEEN) ?? ""); if (x.at) return x; } catch { /* the first time */ } return { from: Math.floor(Date.now() / 1000), at: {} }; }
  let seen = $state.raw(load()), words = $state("");
  let all = $derived(live.machines.flatMap((m) => m.sessions.filter((s) => !s.routine).map((s) => ({ ...s, m }))));  // what a routine did: its own screen
  $effect(() => {  // the open one is read as it comes, while somebody looks
    const s = all.find((x) => x.id === current);
    if (!s || document.visibilityState !== "visible" || (seen.at[s.id] ?? 0) >= s.at) return;
    const there = new Set(all.map((x) => x.id));
    seen = { from: seen.from, at: { ...Object.fromEntries(Object.entries(seen.at).filter(([id]) => there.has(id))), [s.id]: s.at } };
    set(SEEN, JSON.stringify(seen));
  });
  $effect(() => { if (!get(SEEN)) set(SEEN, JSON.stringify(seen)); });
  const model = (s: Session & { m: Machine }) => works(s, s.m.agents.find((a) => a.id === s.agent)).split(" · ")[0];
  // What was said in them is on the server: asked a moment after the last letter.
  let said = $state.raw<{ words: string; found: Map<string, string> } | null>(null), looks = $state(false);
  $effect(() => {
    const now = words.trim(), ask = now.length > 1 && !nav.offline;
    said = null;
    looks = ask;
    if (!ask) return;
    const timer = setTimeout(async () => {
      let got: { id: string; piece: string }[] = [];
      try { got = (await api.act("agent", "find", { words: now })).found; } catch { /* the names are searched in any case */ }
      if (words.trim() === now) { said = { words: now, found: new Map(got.map((x) => [x.id, x.piece])) }; looks = false; }
    }, 300);
    return () => clearTimeout(timer);
  });
  const named = (s: Session & { m: Machine }) => found(words.trim(), s.title, nameOf(s.m, s.agent), model(s), s.cwd, s.m.name);
  let rows = $derived(words.trim() ? all.filter((s) => named(s) || said?.found.has(s.id)) : all);
  const dayOf = (at: number) => when(at).slice(0, 10), clock = (at: number) => when(at).slice(11);
  let today = $derived(live.machines && dayOf(Date.now() / 1000)), before = $derived(live.machines && dayOf(Date.now() / 1000 - 86400));
  const day = (at: number) => { const d = dayOf(at); return d === today ? "" : (d === before ? t("agent.yesterday") : d) + " "; };
  const times = (s: { made: number; at: number }) => (s.made && s.at - s.made > 60 ? `${day(s.made)}${clock(s.made)} – ${dayOf(s.made) === dayOf(s.at) ? "" : day(s.at)}${clock(s.at)}` : day(s.at) + clock(s.at));
  // A project closed here stays closed on this device; what works, asks or is open now is seen all the same. A search looks into all.
  const SHUT = ours("agentShut");
  function shutNow(): string[] { try { const x = JSON.parse(get(SHUT) ?? "[]"); return Array.isArray(x) ? x : []; } catch { return []; } }
  let shut = $state.raw(shutNow());
  function turn(key: string) { const now = shutNow(); shut = now.includes(key) ? now.filter((x) => x !== key) : [...now, key].slice(-200); set(SHUT, JSON.stringify(shut)); }
  const news = (s: Session & { m: Machine }) => s.id !== current && isNew(s, seen.at, seen.from);
  let groups = $derived(byProject(rows, (s) => s.m.id).map((g) => ({ ...g, closed: !words.trim() && shut.includes(g.key) })));
</script>

<div class="head"><input type="search" placeholder={t("agent.search")} aria-label={t("agent.search")} bind:value={words} />
  <button class="btn new" title={t("agent.new")} aria-label={t("agent.new")} onclick={() => pick("")}><svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round"/></svg></button></div>
<ul class="list">
  {#each begun as o (o.id)}
    <li><button class="one" class:on={current === o.session} onclick={() => pick(o.session)}><span class="what">{o.text}</span><span class="muted small">{nameOf(live.machines.find((m) => m.id === o.machine), o.new.agent)} · {o.refused ? t("agent.state.failed") : t("agent.state.waits")}</span></button></li>
  {/each}
</ul>
{#each groups as g (g.key)}
  <h2><button class="project" aria-expanded={!g.closed} title={g.rows[0].cwd} onclick={() => turn(g.key)} disabled={!!words.trim()}>
    <svg class:closed={g.closed} viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M6 9l6 6 6-6" stroke="currentColor" stroke-width="2.4" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
    <span class="name">{g.name || "–"}</span>
    {#if g.closed && g.rows.some(news)}<span class="new dot" role="img" aria-label={t("agent.isNew")}></span>{/if}
    <span class="muted many">{g.rows.length}</span></button></h2>
  <ul class="list">
    {#each g.closed ? g.rows.filter((s) => busy(s) || s.id === current) : g.rows as s (s.id)}
      <li><button class="one" class:on={current === s.id} onclick={() => pick(s.id)}>
        <span class="what">{#if news(s)}<span class="new dot" role="img" aria-label={t("agent.isNew")}></span>{/if}{s.title || t("agent.new")}</span>
        <span class="muted small">{#if s.state !== "idle"}<b class="state {s.state}">{t("agent.state." + s.state)}</b>{" · "}{/if}{nameOf(s.m, s.agent)}{model(s) ? ` · ${model(s)}` : ""}{live.machines.length > 1 ? ` · ${s.m.name}` : ""}{s.m.online ? "" : ` (${t("agent.off")})`}</span>
        <span class="muted small">{times(s)}</span>
        {#if words.trim() && said?.found.get(s.id)}<span class="small piece">{said.found.get(s.id)}</span>{/if}
      </button></li>
    {/each}
  </ul>
{/each}
{#if live.known && !rows.length && !begun.length}<p class="muted small none">{t(looks ? "agent.looks" : words ? "agent.noneFound" : "agent.none")}</p>{/if}

<style>
  .head { display: flex; gap: 0.4rem; margin-bottom: 0.3rem; }
  .btn.new { flex: 0 0 auto; padding: 0 0.7rem; }
  input { flex: 1; min-width: 0; padding: 0.4rem 0.7rem; }
  .list > li { border: none; padding: 0; }
  h2 { margin: 0.5rem 0 0; }
  .project { display: flex; align-items: center; gap: 0.35rem; width: 100%; min-height: 34px; padding: 0.25rem 0.6rem 0.25rem 0.3rem; border: none; border-radius: var(--cornerS); background: none; cursor: pointer;
    font-size: 0.8rem; font-weight: 600; text-align: left; }
  .project:disabled { cursor: default; } .project:not(:disabled):hover { background: var(--c-primarySoft); }
  .project svg { flex: 0 0 auto; color: var(--c-textMuted); transition: transform 0.15s; } .project svg.closed { transform: rotate(-90deg); }
  .project .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .project .dot { margin: 0; flex: 0 0 auto; } .many { font-weight: 400; font-size: 0.75rem; }
  @media (prefers-reduced-motion: reduce) { .project svg { transition: none; } }
  .one { display: block; width: 100%; text-align: left; background: none; border: none; border-radius: var(--corner); padding: 0.5rem 0.6rem; cursor: pointer; }
  .one:hover, .one.on { background: var(--c-primarySoft); }
  .one .what { display: block; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .one .small { display: block; font-size: 0.78rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .one .piece { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; color: var(--c-text); opacity: 0.8; }
  .dot { display: inline-block; width: 0.55rem; height: 0.55rem; border-radius: 50%; background: var(--c-primary); margin-right: 0.4rem; }
  .state { font-weight: 600; } .state.asks { color: var(--c-warning); } .state.running { color: var(--c-primaryText); } .state.failed { color: var(--c-danger); }
  .none { padding: 0 0.6rem; }
</style>
