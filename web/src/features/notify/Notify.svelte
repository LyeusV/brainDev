<script lang="ts">
  import { onMount } from "svelte";
  import { api, ApiError } from "../../lib/api";
  import { started } from "../../lib/features";
  import { errorText, t } from "../../lib/i18n";
  import { nav } from "../../lib/nav.svelte";
  import { show } from "../../lib/toast.svelte";
  import { me } from "../devices/device";
  import { possible, switchOff, switchOn } from "./push";

  let on = $state(false), detail = $state(true), busy = $state(false);
  const apple = /iPhone|iPad/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  async function look() {
    const mine = await me();
    on = !!mine?.push && possible() && Notification.permission === "granted";
    if (mine) detail = (await api.panel("devices")).devices.find((x: any) => x.id === mine.id)?.detail ?? true;
  }
  onMount(() => { started().then(look).catch(() => {}); });
  async function run(job: () => Promise<unknown>) {
    busy = true;
    try { await job(); } catch (e) { show(e instanceof ApiError ? errorText(e) : t("notify.failed"), "error"); }
    await look().catch(() => {});
    busy = false;
  }
  const act = async (action: string, body: any = {}) => api.act("notify", action, { device: (await me())?.id, ...body });
</script>

<section class="card">
  <h2>{t("notify.title")}</h2>
  {#if !possible()}<p class="muted">{t(apple ? "notify.iphone" : "notify.cannot")}</p>
  {:else}
    <div class="row wrap"><span class="lbl">{t("notify.here")}</span>
      <button class="btn small" class:ghost={!on} disabled={busy || nav.offline} onclick={() => !on && run(async () => { if (!(await switchOn())) show(t("notify.denied"), "error"); })}>{t("notify.on")}</button>
      <button class="btn small" class:ghost={on} disabled={busy || nav.offline} onclick={() => on && run(switchOff)}>{t("notify.off")}</button>
      {#if on}<button class="btn ghost small" disabled={busy || nav.offline} onclick={() => run(async () => { await act("test"); show(t("notify.tested"), "ok"); })}>{t("notify.test")}</button>{/if}</div>
    {#if on}<div class="row wrap"><span class="lbl">{t("notify.detail")}</span>
      <button class="btn small" class:ghost={!detail} disabled={busy || nav.offline} onclick={() => run(() => act("detail", { on: true }))}>{t("notify.detailOn")}</button>
      <button class="btn small" class:ghost={detail} disabled={busy || nav.offline} onclick={() => run(() => act("detail", { on: false }))}>{t("notify.detailOff")}</button></div>{/if}
    <p class="muted small">{t("notify.help")}</p>
    {#if /Android/.test(navigator.userAgent)}<p class="muted small">{t("notify.chrome")}</p>{/if}
  {/if}
</section>

<style>
  .row { gap: 0.5rem; align-items: center; margin-top: 0.6rem; }
  .lbl { min-width: 5.5rem; }
</style>
