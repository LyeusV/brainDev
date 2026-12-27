<script lang="ts">
  // Settings > Devices: who opens this page, which computers are connected, what happened. A device is approved for a computer with the
  // code that computer shows (`brain device add`).
  import { onMount } from "svelte";
  import { api } from "../../lib/api";
  import { errorText, t, when } from "../../lib/i18n";
  import { started } from "../../lib/features";
  import { nav } from "../../lib/nav.svelte";
  import { show } from "../../lib/toast.svelte";
  import { change, me, proof, type Me } from "./device";
  import { hello } from "./hello";

  let d = $state.raw<any>(null), mine = $state.raw<Me | undefined>(undefined), error = $state(""), busy = $state("");
  let code = $state<Record<string, string>>({}), said = $state<Record<string, string>>({}), name = $state("");
  let shown: HTMLElement | undefined = $state();

  async function load() {
    try { d = await api.panel("devices"); mine = await me(); if (!name) name = mine?.name ?? ""; error = ""; } catch (e) { error = d ? "" : errorText(e); }
  }
  onMount(() => {
    started().then(load);
    const every = window.setInterval(() => { if (!nav.offline && !busy && document.visibilityState === "visible" && shown?.checkVisibility()) load(); }, 5000);
    return () => clearInterval(every);
  });
  const names = (ids: string[]) => d.machines.filter((m: any) => ids.includes(m.id)).map((m: any) => m.name).join(", ");
  const approved = (m: any) => d.devices.some((x: any) => x.id === mine?.id && x.approved.includes(m.id));

  async function act(action: string, body: any) {
    try { d = await api.act("devices", action, body); } catch (e) { show(errorText(e), "error"); }
  }
  let agents = $derived(!!nav.status?.panels.includes("agent"));  // what an approval is for
  async function remove(x: any) {
    if (!confirm(t("devices.removeSure", { name: x.name }))) return;
    await act("remove", { id: x.id });
    if (x.id === mine?.id) location.reload();  // this one begins anew
  }
  async function rename(e: Event) {
    e.preventDefault();
    if (!name.trim() || !nav.status) return;
    await change({ name: name.trim() });
    try { await hello(nav.status.csrf, document.documentElement.lang); await load(); show(t("settings.saved"), "ok"); }
    catch (err) { show(errorText(err), "error"); }
  }
  async function approve(e: Event, m: any) {
    e.preventDefault();
    busy = m.id; said[m.id] = t("devices.waits", { name: m.name });
    let state = "gone";
    try {
      const { attempt } = await api.act("devices", "approve", { machine: m.id, device: mine!.id, ...(await proof(code[m.id] ?? "", m.id)) });
      for (let n = 0; n < 45; n++) {
        await new Promise((done) => setTimeout(done, 1000));
        const now = (await api.panel("devices", { attempt })).state;
        if (now !== "asked") { state = now; break; }
      }
      said[m.id] = t(`devices.state.${state}`, { name: m.name });
      if (state === "ok") code[m.id] = "";
    } catch (err) { said[m.id] = errorText(err); }
    busy = "";
    await load();
  }
</script>

<section class="card" id="devices" style="scroll-margin-top: calc(var(--headH, 57px) + 0.6rem)" bind:this={shown}>
  <h2>{t("devices.title")}</h2>
  {#if error}<p class="muted">{error}</p>{/if}
  {#if d}
    <ul class="list">{#each d.devices as x (x.id)}
      <li class="one"><div class="grow"><strong>{x.name}</strong>{#if x.id === mine?.id} <span class="tag ok">{t("devices.this")}</span>{/if}
        <div class="muted small">{[t("devices.seen", { d: when(x.seen) }), x.country, x.ip, x.push ? t("devices.push") : "", x.approved.length ? t("devices.approvedBy", { n: names(x.approved) }) : ""].filter(Boolean).join(" · ")}</div></div>
        <button class="btn ghost small" disabled={nav.offline} onclick={() => remove(x)}>{t("devices.remove")}</button></li>
    {/each}</ul>
    {#if mine}
      <form class="row wrap" onsubmit={rename}>
        <input type="text" class="grow" bind:value={name} maxlength="60" aria-label={t("devices.name")} />
        <button class="btn small" type="submit" disabled={nav.offline || name.trim() === mine.name || !name.trim()}>{t("settings.save")}</button>
      </form>
    {/if}
    <h3>{t("devices.machines")}</h3>
    {#if !d.machines.length}<p class="muted small">{t("devices.noMachine")}</p>{/if}
    <ul class="list">{#each d.machines as m (m.id)}
      <li class="one"><div class="grow"><strong>{m.name}</strong> {#if approved(m)}<span class="tag ok">{t("devices.approved")}</span>{/if}
        <div class="muted small">{[m.os, t("devices.seen", { d: when(m.seen) })].filter(Boolean).join(" · ")}</div>
        {#if m.lockedUntil * 1000 > Date.now()}<p class="small">{t("devices.lockedUntil", { d: when(m.lockedUntil) })}</p>
        {:else if m.asks && mine}
          <form class="row wrap" onsubmit={(e) => approve(e, m)}>
            <input type="text" class="code" bind:value={code[m.id]} autocomplete="off" autocapitalize="characters" spellcheck="false" maxlength="12" placeholder="ABCD-EFGH" aria-label={t("devices.code", { name: m.name })} />
            <button class="btn small" type="submit" disabled={!!busy || nav.offline || (code[m.id] ?? "").replace(/[^0-9a-z]/gi, "").length !== 8}>{t("devices.approve")}</button>
          </form>
        {:else if agents && !approved(m)}<p class="muted small">{t("devices.askThere")}</p>{/if}
        {#if said[m.id]}<p class="small" role="status">{said[m.id]}</p>{/if}</div>
        <button class="btn ghost small" disabled={nav.offline} onclick={() => confirm(t("devices.removeMachineSure", { name: m.name })) && act("removeMachine", { id: m.id })}>{t("devices.remove")}</button></li>
    {/each}</ul>
    {#if agents}<p class="muted small">{t("devices.unused", { n: d.unusedDays })}</p>{/if}
    <details><summary>{t("devices.log", { n: d.logDays })}</summary>
      <ul class="list small">{#each d.log as x}
        <li>{when(x.at)} · {t(`devices.log.${x.what}`)} · {[x.name, x.machine, x.text, x.country, x.ip].filter(Boolean).join(" · ")}</li>
      {:else}<li class="muted">{t("devices.noLog")}</li>{/each}</ul></details>
  {:else if !error}<p class="muted">{t("loading")}</p>{/if}
</section>

<style>
  .one { display: flex; gap: 0.6rem; align-items: flex-start; }
  .one .grow { min-width: 0; overflow-wrap: anywhere; }
  form { gap: 0.5rem; margin: 0.5rem 0; }
  form .grow { min-width: min(12rem, 100%); }
  .code { width: 11rem; font-variant-numeric: tabular-nums; letter-spacing: 0.08em; text-transform: uppercase; }
  h3 { margin: 1rem 0 0.3rem; }
  summary { cursor: pointer; }
</style>
