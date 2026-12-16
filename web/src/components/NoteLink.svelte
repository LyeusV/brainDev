<script lang="ts">
  import { go } from "../lib/nav.svelte";
  let { path, label = "" }: { path: string; label?: string } = $props();
</script>

<a class="path" href={"#notes/" + path} onclick={(e) => { e.preventDefault(); go("notes", path); }}>{label || path}</a>
