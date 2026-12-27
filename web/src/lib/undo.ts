// The Undo of a delete: everything deleted on the page is in the trash, this puts one entry back; a delete that still
// waits here is taken back.
import { t } from "./i18n";
import { change } from "./load.svelte";
import { putBack, take, type Item } from "./queue";
import { show } from "./toast.svelte";

/** out: what change() gave for the delete. */
export function undoable(text: string, out: { trashed?: string; queued?: string; dropped?: Item[] }, after: () => void): void {
  if (!out.trashed && !out.queued && !out.dropped) return;
  show(text, "info", { label: t("undo"), run: async () => {
    if (out.dropped) putBack(out.dropped);
    else if (out.trashed || !(await take(out.queued!))) {  // gone meanwhile: the Trash screen has it
      if (out.trashed) await change("trash", "restore", { id: out.trashed }, text); else show(t("trash.sentAlready"));
    }
    after();
  } });
}
