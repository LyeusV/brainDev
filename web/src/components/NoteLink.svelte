<script lang="ts">
  // A link to a note: its title (core/names.py title()) and, when that is not the file name, the path under it.
  import { go } from "../lib/nav.svelte";
  let { path, label = "" }: { path: string; label?: string } = $props();
</script>

<a class="noteLink" href={"#notes/" + path} onclick={(e) => { e.preventDefault(); go("notes", path); }}>{#if label}<span class="linkTitle">{label}</span>{/if}<span class="path">{path}</span></a>

<style>
  .noteLink { display: inline-grid; min-width: 0; }
  .linkTitle { font-weight: 600; color: var(--c-text); overflow-wrap: anywhere; }
  .noteLink:hover .linkTitle { color: var(--c-primary); }
</style>
