<script lang="ts">
  // The sessions that were made with the terminal in a folder, to go on with one of them here.
  import { api } from "../../lib/api";
  import { newId } from "../../lib/drafts";
  import { errorText, t, when } from "../../lib/i18n";
  import { live, order, type Machine } from "./live.svelte";
  let { onOpen, nameOf }: { onOpen: (id: string) => void; nameOf: (m: Machine | undefined, id: string | undefined) => string } = $props();
  let shown = $state(false), at = $state(""), agent = $state(""), cwd = $state(""), found = $state<any[] | null>(null), said = $state(""), silent = $state(false), asked = 0;
  let machines = $derived(live.machines.filter((m) => m.approved && m.online)), m = $derived(machines.find((x) => x.id === at) ?? machines[0]);
  let who = $derived(m?.agents.find((a) => a.id === agent) ?? m?.agents[0]), where = $derived(m?.folders.find((f) => f.path === cwd) ?? m?.folders[0]);

  async function look() {
    if (!m || !who || !where) return;
    const mine = ++asked;
    found = null; silent = false; said = t("agent.looking");
    const id = await order(m.id, "look", { agent: who.id, cwd: where.path });
    for (let n = 0; id && n < 60 && mine === asked && shown; n++) {
      await new Promise((done) => setTimeout(done, n < 5 ? 500 : 1500));
      try {
        const out = (await api.act("agent", "look", { id })).look;
        if (mine !== asked) return;
        if (out?.error) { said = t("error." + out.error).startsWith("error.") ? out.error : t("error." + out.error); return; }
        if (out) { found = out.past; said = out.past.length ? "" : t("agent.noPast"); return; }
      } catch (e) { said = errorText(e); }
    }
    if (mine !== asked) return;
    silent = !!id && shown;
    said = silent ? t("agent.lookOff") : "";
  }
  async function take(x: any) {
    const session = newId();
    if (await order(m!.id, "open", { session, agent: who!.id, cwd: where!.path, native: x.native })) { live.expects = session; onOpen(session); }
  }
</script>

{#if m && who}
  <details ontoggle={(e) => { shown = e.currentTarget.open; if (shown && !found) look(); }}><summary>{t("agent.terminal")}</summary>
    <div class="row wrap">
      {#if machines.length > 1}<select aria-label={t("agent.machine")} value={m.id} onchange={(e) => { at = e.currentTarget.value; look(); }}>{#each machines as x (x.id)}<option value={x.id}>{x.name}</option>{/each}</select>{/if}
      <select aria-label={t("agent.agent")} value={who.id} onchange={(e) => { agent = e.currentTarget.value; look(); }}>{#each m.agents as a (a.id)}<option value={a.id}>{nameOf(m, a.id)}</option>{/each}</select>
      <select aria-label={t("agent.folder")} value={where?.path} onchange={(e) => { cwd = e.currentTarget.value; look(); }}>{#each m.folders as f (f.path)}<option value={f.path}>{f.name}</option>{/each}</select>
    </div>
    {#if said}<p class="muted small" role="status">{said} {#if silent}<button class="btn small ghost" onclick={look}>{t("agent.retry")}</button>{/if}</p>{/if}
    <ul class="list">{#each found ?? [] as x (x.native)}<li><button class="past" onclick={() => take(x)}>{x.title} <span class="muted small">{when(x.at)}</span></button></li>{/each}</ul>
  </details>
{/if}

<style>
  details { max-width: 34rem; margin: 0 auto; }
  select { width: auto; max-width: 100%; padding: 0.35rem 0.6rem; }
  .row { margin: 0.6rem 0; gap: 0.4rem; }
  .past { width: 100%; text-align: left; background: none; border: none; cursor: pointer; overflow-wrap: anywhere; padding: 0.2rem 0; }
  .past:hover { color: var(--c-primaryText); }
</style>
