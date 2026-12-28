<script lang="ts">
  // The screen of a part that is switched off: what it is for and how it goes on (lib/parts.ts).
  import Head from "../components/Head.svelte";
  import { errorText, t } from "../lib/i18n";
  import { panel } from "../lib/load.svelte";
  import { nav } from "../lib/nav.svelte";
  import { aboutOf, switchPart, type Part } from "../lib/parts";
  import { show } from "../lib/toast.svelte";
  const p = panel("settings", undefined, false);
  let part = $derived((p.data?.parts as Part[] | undefined)?.find((x) => x.name === nav.panel)), busy = $state(false);
  let local = $derived(nav.status?.mode === "local" && nav.panel === "agent");
  async function on() { busy = true; try { await switchPart(part!, true); } catch (e) { show(errorText(e), "error"); busy = false; } }
</script>

<Head title={t("panel." + nav.panel)} />
<section class="card">
  <p><span class="tag">{t("part.off")}</span></p>
  {#if part}
    <p>{@html aboutOf(part)}</p>
    {#if local}<p class="muted">{t("part.server")}</p>
    {:else if part.can}<button class="btn" disabled={busy || nav.offline || nav.status?.readOnly} onclick={on}>{t("part.switchOn")}</button>
    {:else}<p class="muted">{t(part.whole ? "part.how" : "part.howHere")}</p><pre class="note">{part.how}</pre>{/if}
  {:else}<p class="muted">{p.error || t("loading")}</p>{/if}
</section>
