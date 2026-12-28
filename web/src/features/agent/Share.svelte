<script lang="ts">
  // Under Capture: what is in its form goes to a session instead, into its text box. It is sent there, by the user.
  import { onMount } from "svelte";
  import { t, when } from "../../lib/i18n";
  import { hand } from "../../lib/hand.svelte";
  import { go } from "../../lib/nav.svelte";
  import type { Shared } from "../../lib/share";
  import { follow, leave, live } from "./live.svelte";
  let { take }: { take: () => Shared } = $props();
  let open = $state(false), left = false;
  let all = $derived(live.machines.filter((m) => m.approved).flatMap((m) => m.sessions).sort((a, b) => b.at - a.at).slice(0, 8));
  const away = () => { if (open && !left) { left = true; leave(); } };
  onMount(() => away);
  function show() { open = !open; if (open) follow(""); else leave(); }
  function pick(to: string) {
    hand.agent = { ...take(), to };
    away();
    go("agent", to || "new");
  }
</script>

<div class="to">
  <button type="button" class="btn ghost small" aria-expanded={open} onclick={show}>{t("agent.share")}</button>
  {#if open}<ul>
    {#if live.machines.some((m) => m.approved)}<li><button type="button" class="pickOne" onclick={() => pick("")}><b>+ {t("agent.new")}</b></button></li>{/if}
    {#each all as s (s.id)}<li><button type="button" class="pickOne" onclick={() => pick(s.id)}><span class="what">{s.title}</span><span class="muted small">{when(s.at)}</span></button></li>{/each}
    {#if live.known && !live.machines.some((m) => m.approved)}<li class="muted small">{t("agent.shareNone")}</li>{/if}
  </ul>{/if}
</div>

<style>
  .to { min-width: 0; }
  ul { list-style: none; margin: 0.5rem 0 0; padding: 0; }
  .pickOne { display: flex; gap: 0.6rem; align-items: baseline; width: 100%; text-align: left; background: none; border: none; border-bottom: 1px solid var(--c-divider); padding: 0.65rem 0.3rem; cursor: pointer; }
  .what { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
