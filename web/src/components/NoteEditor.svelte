<script lang="ts">
  // The editor, loaded on first need. It cannot be loaded (no connection, or the server has a newer page): the text is
  // still there to write on, in a plain box.
  import { loadEditor } from "../lib/editorLoad";
  import { t } from "../lib/i18n";

  let props: { value: string; onChange: (text: string) => void; onSave: () => void; focus?: boolean; placeholder?: string; compact?: boolean;
    onSubmit?: (() => void) | null; picturesPrivate?: boolean; past?: { state?: any }; onLate: (insert: string, at: number, was: string) => void } = $props();
  let load = $state(loadEditor());
</script>

{#await load}<p class="muted small">{t("loading")}</p>
{:then Editor}<Editor {...props} />
{:catch}
  <p class="muted small">{t("editor.plain")} <button type="button" class="btn ghost small" onclick={() => (load = loadEditor())}>{t("retry")}</button></p>
  <textarea class="editor" value={props.value} oninput={(e) => props.onChange(e.currentTarget.value)} aria-label={t("notes.writeHere")}></textarea>
{/await}

<style>
  textarea { width: 100%; min-height: 50vh; font: inherit; line-height: 1.65; }
</style>
