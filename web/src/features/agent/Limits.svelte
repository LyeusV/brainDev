<script lang="ts">
  // How much of the agent's subscription is used and when it begins anew. Asked when it is seen, once a minute at most.
  import { t, when } from "../../lib/i18n";
  import { limitsOf, type Limit } from "./live.svelte";
  let { machine, agent, cwd, tells, name }: { machine: string; agent: string; cwd: string; tells: boolean; name: string } = $props();
  let found = $state.raw<Limit[] | null | undefined>();  // undefined: asked, no answer yet; null: it did not come
  $effect(() => {
    let on = true;
    found = undefined;
    if (tells) limitsOf(machine, agent, cwd).then((x) => { if (on) found = x; });
    return () => { on = false; };
  });
  const until = (at: number) => { const text = when(at); return at * 1000 - Date.now() < 20 * 3_600_000 ? text.slice(11) : text; };
</script>

{#if !tells || found === null}<p class="muted small limits">{t(tells ? "agent.limit.failed" : "agent.limit.none", { name })}</p>
{:else if found === undefined}<p class="muted small limits">{t("agent.limit.asks")}</p>
{:else if found.length}<div class="limits">{#each found as x}
  <div class="muted small"><span class="name">{t("agent.limit." + x.of)}{x.model ? ` (${x.model})` : ""}</span>
    <span class="bar" role="img" aria-label="{x.used}%"><i class:much={x.used >= 80} style="width: {Math.min(100, x.used)}%"></i></span>
    <span>{t("agent.limit.used", { n: x.used })}{x.resets * 1000 > Date.now() ? ` · ${t("agent.limit.resets", { at: until(x.resets) })}` : ""}</span></div>{/each}</div>{/if}

<style>
  .limits { grid-column: 1 / -1; display: grid; gap: 0.25rem; }
  .limits > div { display: flex; align-items: center; gap: 0.5rem; font-size: 0.75rem; }
  .name { min-width: 3.2rem; } .bar { flex: 0 1 3rem; height: 0.35rem; border-radius: var(--cornerRound); background: var(--c-divider); overflow: hidden; }
  .bar i { display: block; height: 100%; background: var(--c-primary); } .bar i.much { background: var(--c-warning); }
</style>
