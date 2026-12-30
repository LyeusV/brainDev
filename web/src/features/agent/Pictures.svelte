<script lang="ts">
  // The files of a message: a picture small with its name, a touch enlarges it.
  import { t } from "../../lib/i18n";
  import { pictureOf } from "./live.svelte";
  let { files, onRemove }: { files: { name: string; sha?: string }[]; onRemove?: (n: number) => void } = $props();
  let bad = $state<Record<string, boolean>>({});  // the server has it no more
  const isPicture = (f: { name: string; sha?: string }) => !!f.sha && !bad[f.sha] && /\.(png|jpe?g|gif|webp)$/i.test(f.name);
</script>

<div class="files">
  {#each files as f, n}
    <span class="file">{#if isPicture(f)}<img data-large src={pictureOf(f.sha!)} alt={f.name} onerror={() => (bad[f.sha!] = true)} />{/if}<span class="name">{f.name}</span>{#if onRemove}<button class="x" aria-label="{t('agent.takeBack')}: {f.name}" onclick={() => onRemove(n)}>×</button>{/if}</span>
  {/each}
</div>

<style>
  .files { display: flex; flex-wrap: wrap; gap: 0.35rem; }
  .file { display: inline-flex; align-items: center; gap: 0.4rem; max-width: 100%; border: 1px solid var(--c-divider); border-radius: var(--corner); background: var(--c-bg); padding: 0.2rem 0.5rem 0.2rem 0.2rem; font-size: 0.78rem; color: var(--c-textMuted); }
  img { width: 3rem; height: 3rem; object-fit: cover; border-radius: var(--cornerS); cursor: zoom-in; flex-shrink: 0; }
  .name { max-width: 9rem; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; padding-left: 0.3rem; }
  .x { background: none; border: none; cursor: pointer; min-width: 1.8rem; min-height: 1.8rem; font-size: 1.1rem; }
</style>
