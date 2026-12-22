// The Undo of a delete: everything deleted on the page is in the trash; this puts one entry back.
import { api } from "./api";
import { errorText, t } from "./i18n";
import { show } from "./toast.svelte";

export const RESTORED = "brain:restored";  // the Trash screen reloads on it

export function undoable(text: string, trashed: string, after: () => void): void {
  show(text, "info", { label: t("undo"), run: async () => {
    try { await api.act("trash", "restore", { id: trashed }); } catch (err) { show(errorText(err), "error"); }
    window.dispatchEvent(new Event(RESTORED));
    after();
  } });
}
