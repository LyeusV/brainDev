<script lang="ts">
  // A link to a note: its file name, the folder it is in and, when given, its first line and a small picture (a tap enlarges it).
  import { go } from "../lib/nav.svelte";
  import { toHash } from "../lib/hash";
  let { path, first = "", picture = "" }: { path: string; first?: string; picture?: string } = $props();  // picture: the name of the one it shows
  let cut = $derived(path.lastIndexOf("/"));
</script>

<span class="line">
{#if picture}<img class="thumb" data-large loading="lazy" src={"/api/files/raw?" + new URLSearchParams({ name: picture, from: path })} alt="" onerror={(e) => ((e.currentTarget as HTMLElement).style.display = "none")} />{/if}
<a class="noteLink" href={toHash("notes", path)} onclick={(e) => { e.preventDefault(); go("notes", path); }}>
  <span><span class="name">{path.slice(cut + 1).replace(/\.md$/, "")}</span>{#if cut > 0}<span class="folder muted small">{path.slice(0, cut)}</span>{/if}</span>
  {#if first}<span class="first muted small">{first}</span>{/if}
</a>
</span>

<style>
  .line { display: flex; align-items: center; gap: 0.7rem; min-width: 0; }
  .thumb { flex-shrink: 0; width: 44px; height: 44px; object-fit: cover; border-radius: var(--cornerS); border: 1px solid var(--c-border); cursor: zoom-in; }
  .noteLink { display: inline-grid; min-width: 0; max-width: 100%; }
  .name { font-weight: 600; color: var(--c-text); overflow-wrap: anywhere; }
  .folder { margin-left: 0.5rem; }
  .noteLink:hover .name { color: var(--c-primary); }
  .first { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
