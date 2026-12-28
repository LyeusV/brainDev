<script lang="ts">
  // The files that changed while the agent worked, each with its differences behind a touch.
  import { t, when } from "../../lib/i18n";
  import type { Total } from "./chat";
  let { files }: { files: Total[] } = $props();
  const parts = (path: string) => { const n = path.lastIndexOf("/") + 1; return [path.slice(0, n), path.slice(n)]; };
  const kind = (line: string) => (line[0] === "+" ? "plus" : line[0] === "-" ? "minus" : line.startsWith("@@") ? "at" : "");
</script>

{#snippet sum(plus: number, minus: number)}{#if plus}<span class="plusN">+{plus}</span>{/if}{#if minus} <span class="minusN">−{minus}</span>{/if}{/snippet}
<ul>{#each files as f (f.path)}{@const [folder, name] = parts(f.path)}
  <li><details><summary class="small"><span class="path" title={f.path}><b class:gone={f.how === "gone"}>{name}</b> <span class="muted">{folder}</span></span><span class="n">{#if f.how}<span class="muted">{t("agent.file." + f.how)}</span> {/if}{@render sum(f.plus, f.minus)}</span></summary>
    {#each f.turns as { at, x }, n (n)}
      {#if f.turns.length > 1}<div class="muted small">{when(at)}</div>{/if}
      {#if x.was}<div class="muted small">{t("agent.file.was", { path: x.was })}</div>{/if}
      {#if x.diff}<pre class="note">{#each x.diff.split("\n") as line, i (i)}<span class={kind(line)}>{line || " "}</span>{/each}</pre>{/if}
      {#if x.plus === null}<p class="muted small">{t("agent.file.noText")}</p>{:else if x.cut}<p class="muted small">{t("agent.file.cut")}</p>{/if}
    {/each}</details></li>{/each}</ul>

<style>
  ul { list-style: none; margin: 0.2rem 0; padding: 0; }
  li { border-bottom: 1px solid var(--c-divider); } li:last-child { border-bottom: none; }
  summary { display: flex; gap: 0.6rem; align-items: baseline; padding: 0.45rem 0; cursor: pointer; }
  .path { flex: 1; min-width: 0; overflow-wrap: anywhere; } .gone { text-decoration: line-through; }
  .n { white-space: nowrap; font-variant-numeric: tabular-nums; }
  .muted + .plusN, .muted + .minusN, .plusN + .minusN { margin-left: 0.4rem; } .plusN { color: var(--c-success); } .minusN { color: var(--c-danger); }
  pre { overflow-x: auto; white-space: pre; font-size: 0.78rem; line-height: 1.45; max-height: 60vh; overflow-y: auto; }
  pre span { display: block; width: max-content; min-width: 100%; }
  .plus { background: color-mix(in srgb, var(--c-success) 16%, transparent); } .minus { background: color-mix(in srgb, var(--c-danger) 14%, transparent); }
  .at { color: var(--c-textMuted); }
</style>
