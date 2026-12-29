<script lang="ts">
  // The sessions of all computers: beside the chat, over it on a phone, or as a screen of its own there.
  import { get, ours, set } from "../../lib/browser";
  import { api } from "../../lib/api";
  import { t, when } from "../../lib/i18n";
  import { nav } from "../../lib/nav.svelte";
  import { base } from "./chat";
  import { live, type Machine, type Session } from "./live.svelte";
  import { found, grouped, isNew, works } from "./sessions";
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
  const times = (s: { made: number; at: number }) => (s.made && s.at - s.made > 60 ? `${dayOf(s.made) === dayOf(s.at) ? "" : dayOf(s.made) + " "}${clock(s.made)} – ${clock(s.at)}` : clock(s.at));
</script>

<div class="head"><input type="search" placeholder={t("agent.search")} aria-label={t("agent.search")} bind:value={words} />
  <button class="btn new" title={t("agent.new")} aria-label={t("agent.new")} onclick={() => pick("")}><svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M12 5v14M5 12h14" stroke="currentColor" stroke-width="2.2" fill="none" stroke-linecap="round"/></svg>{t("agent.newShort")}</button></div>
<ul class="list">
  {#each begun as o (o.id)}
    <li><button class="one" class:on={current === o.session} onclick={() => pick(o.session)}><span class="what">{o.text}</span><span class="muted small">{nameOf(live.machines.find((m) => m.id === o.machine), o.new.agent)} · {o.refused ? t("agent.state.failed") : t("agent.state.waits")}</span></button></li>
  {/each}
</ul>
{#each grouped(rows, dayOf) as g (g.day)}
  <h2 class="day">{g.day === "" ? t("agent.now.group") : g.day === today ? t("agent.today") : g.day === before ? t("agent.yesterday") : g.day}</h2>
  <ul class="list">
    {#each g.rows as s (s.id)}
      <li><button class="one" class:on={current === s.id} onclick={() => pick(s.id)}>
        <span class="what">{#if s.id !== current && isNew(s, seen.at, seen.from)}<span class="new dot" role="img" aria-label={t("agent.isNew")}></span>{/if}{s.title || t("agent.new")}</span>
        <span class="muted small">{#if s.state !== "idle"}<b class="state {s.state}">{t("agent.state." + s.state)}</b>{" · "}{/if}{nameOf(s.m, s.agent)}{model(s) ? ` · ${model(s)}` : ""} · {base(s.cwd)}{live.machines.length > 1 ? ` · ${s.m.name}` : ""}{s.m.online ? "" : ` (${t("agent.off")})`}</span>
        <span class="muted small">{times(s)}</span>
        {#if words.trim() && said?.found.get(s.id)}<span class="small piece">{said.found.get(s.id)}</span>{/if}
      </button></li>
    {/each}
  </ul>
{/each}
{#if live.known && !rows.length && !begun.length}<p class="muted small none">{t(looks ? "agent.looks" : words ? "agent.noneFound" : "agent.none")}</p>{/if}

<style>
  .head { display: flex; gap: 0.4rem; margin-bottom: 0.3rem; }
  .btn.new { flex: 0 0 auto; gap: 0.25rem; padding: 0.35rem 0.7rem; font-size: 0.86rem; }
  input { flex: 1; min-width: 0; padding: 0.4rem 0.7rem; }
  .list > li { border: none; padding: 0; }
  .day { font-size: 0.72rem; color: var(--c-textMuted); margin: 0.7rem 0.6rem 0.2rem; letter-spacing: 0.04em; }
  .one { display: block; width: 100%; text-align: left; background: none; border: none; border-radius: 10px; padding: 0.5rem 0.6rem; cursor: pointer; }
  .one:hover, .one.on { background: var(--c-primarySoft); }
  .one .what { display: block; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .one .small { display: block; font-size: 0.78rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .one .piece { white-space: normal; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; color: var(--c-text); opacity: 0.8; }
  .dot { display: inline-block; width: 0.55rem; height: 0.55rem; border-radius: 50%; background: var(--c-primary); margin-right: 0.4rem; }
  .state { font-weight: 600; } .state.asks { color: var(--c-warning); } .state.running { color: var(--c-primaryText); } .state.failed { color: var(--c-danger); }
  .none { padding: 0 0.6rem; }
</style>
