<script lang="ts">
  // A link to a note: its file name, the folder it is in and, when given, its first line.
  import { go } from "../lib/nav.svelte";
  import { toHash } from "../lib/hash";
  let { path, first = "" }: { path: string; first?: string } = $props();
  let cut = $derived(path.lastIndexOf("/"));
</script>

<a class="noteLink" href={toHash("notes", path)} onclick={(e) => { e.preventDefault(); go("notes", path); }}>
  <span><span class="name">{path.slice(cut + 1).replace(/\.md$/, "")}</span>{#if cut > 0}<span class="folder muted small">{path.slice(0, cut)}</span>{/if}</span>
  {#if first}<span class="first muted small">{first}</span>{/if}
</a>

<style>
  .noteLink { display: inline-grid; min-width: 0; max-width: 100%; }
  .name { font-weight: 600; color: var(--c-text); overflow-wrap: anywhere; }
  .folder { margin-left: 0.5rem; }
  .noteLink:hover .name { color: var(--c-primary); }
  .first { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
