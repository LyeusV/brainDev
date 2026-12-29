<script lang="ts">
  // One switch of the brain (runtime/agent/reset.py): an agent whose limit ran out goes on when it begins anew.
  import { onMount } from "svelte";
  import { api } from "../../lib/api";
  import { errorText, t } from "../../lib/i18n";
  import { nav } from "../../lib/nav.svelte";
  import { show } from "../../lib/toast.svelte";
  let on = $state<boolean | null>(null), busy = $state(false);
  onMount(() => { api.panel("agent").then((x: any) => { on = !!x.goOn; }).catch(() => {}); });
  async function turn(to: boolean) {
    if (on === to) return;
    busy = true;
    try { on = (await api.act("agent", "goOnAtReset", { on: to })).goOn; } catch (e) { show(errorText(e), "error"); }
    busy = false;
  }
</script>

{#if on !== null}<section class="card">
  <h2>{t("agent.atReset")}</h2>
  <div class="row wrap"><span>{t("agent.atReset.lbl")}</span>
    <button class="btn small" class:ghost={!on} aria-pressed={on} disabled={busy || nav.offline || nav.status?.readOnly} onclick={() => turn(true)}>{t("agent.atReset.on")}</button>
    <button class="btn small" class:ghost={on} aria-pressed={!on} disabled={busy || nav.offline || nav.status?.readOnly} onclick={() => turn(false)}>{t("agent.atReset.off")}</button></div>
  <p class="muted small">{t("agent.atReset.help")}</p>
</section>{/if}

<style>.row { gap: 0.5rem; align-items: center; }</style>
