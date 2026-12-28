<script lang="ts">
  // Everything that goes on and off, with its state and how it is changed (Settings).
  import { errorText, t } from "../lib/i18n";
  import { nav } from "../lib/nav.svelte";
  import { aboutOf, switchPart, titleOf, type Part } from "../lib/parts";
  import { show } from "../lib/toast.svelte";
  let { parts }: { parts: Part[] } = $props();
  let busy = $state("");
  async function change(p: Part) {
    if (p.on && !confirm(t("part.offSure", { name: titleOf(p).replace(/<[^>]+>/g, "") }))) return;
    busy = p.name;
    try { await switchPart(p, !p.on); } catch (e) { show(errorText(e), "error"); busy = ""; }
  }
</script>

<section class="card" id="parts">
  <h2>{t("part.title")}</h2>
  <ul class="list">
    {#each parts as p (p.name)}
      <li>
        <div class="row"><b class="grow">{@html titleOf(p)}</b>
          <span class="tag" class:quiet={!p.on}>{t(p.on === null ? (p.default ? "part.usually" : "part.usuallyOff") : p.on ? "part.on" : "part.off")}</span>
          {#if p.can}<button class="btn ghost small" disabled={!!busy || nav.offline || nav.status?.readOnly} onclick={() => change(p)}>{t(p.on ? "part.switchOff" : "part.switchOn")}</button>{/if}</div>
        <div class="muted small">{@html aboutOf(p)}</div>
        {#if !p.can}<div class="small muted">{#if p.on !== true}{t("part.toOn")} <code>{p.how}</code>{/if}{#if p.on !== false}{" "}{t("part.toOff")} <code>{p.howOff}</code>{/if}</div>{/if}
      </li>
    {/each}
  </ul>
  <p class="muted small">{t("part.help")}</p>
</section>

<style>
  .quiet { background: none; border: 1px solid var(--c-divider); color: var(--c-textMuted); }
  code { overflow-wrap: anywhere; }
</style>
