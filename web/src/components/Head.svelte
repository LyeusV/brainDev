<script lang="ts">
  import { t } from "../lib/i18n";
  let { title, onRefresh = null, children = null }: { title: string; onRefresh?: (() => void) | null; children?: any } = $props();
</script>

<div class="head">
  <h1>{title}</h1>
  <span class="grow"></span>
  {#if children}{@render children()}{/if}
  {#if onRefresh}<button class="btn ghost small" onclick={onRefresh}>{t("refresh")}</button>{/if}
</div>

<style>
  .head { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 1.1rem; flex-wrap: wrap; }
</style>
