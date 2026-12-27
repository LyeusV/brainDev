// Load a panel's data with loading and error state: const p = panel("tasks"); p.data, p.error, p.reload(), p.send(action, body).
// What waits to be sent (queue.ts) is shown on it as if it were done (overlay.ts); a change goes through that line too, so
// the screen shows it at once and nothing is lost without a connection.
import { ApiError } from "./api";
import { newId } from "./drafts";
import { errorText } from "./i18n";
import { overlay } from "./overlay";
import { capture, chain, drop, onArrived, onQueue, type Item } from "./queue";
import { show } from "./toast.svelte";
import { ops, view } from "./view";

export const SHOWN = "brain:shown";  // the tab is looked at again after a while, or a new day began (App.svelte)

/** Send a change of a panel, through the line. label: what the user reads of it while it waits. The server's answer;
 *  { queued: id }: it waits here; { dropped }: it took back what was never sent; null: refused, or not kept here either (told). */
export async function change(panel: string, action: string, body: any, label: string, more: { id?: string; form?: Item["form"] } = {}): Promise<any> {
  const id = more.id ?? newId();
  try {
    const r = await capture({ id, kind: "act", panel, action, body, text: label, note: "", target: "", form: more.form });
    if (r.queued) return { queued: id };
    if (r.dropped) return { dropped: r.dropped };
    if (!r.refused) return r.out ?? {};
    if (chain(id).length < 2) drop(id);  // the user is still here: told now, the form still has it
    show(errorText({ code: r.refused }), "error");
  } catch (err) { show(errorText(err), "error"); }
  return null;
}

export function panel<T = any>(name: string, query: () => Record<string, string> = () => ({}), live = true) {
  const state = $state({ data: null as (T & { kept?: number }) | null, error: "", loading: true });
  let given: any = null;  // as the server gave it, without what waits
  const draw = () => { state.data = overlay(name, given, ops()); };
  // Answers may come in another order than they were asked: an older one is never shown over a newer one. An answer to a
  // change counts as asked when it came: what was asked before it may not know the change.
  let asked = 0, shown = 0;
  function take(n: number, data: any): void {
    if (n <= shown) return;
    shown = n; given = data; state.error = "";
    draw();
  }
  async function reload() {
    const n = ++asked;
    state.loading = true;
    try {
      const data: any = await view<T>(name, query());
      if (!data.kept || !given || given.kept) take(n, data);  // else: what the server gave is newer than what is kept, it stays
      state.error = "";
    } catch (e) {
      if (given && e instanceof ApiError && e.code === "network") show(errorText(e), "error");  // what is shown stays
      else state.error = errorText(e);
    } finally {
      state.loading = false;
    }
  }
  const mine = (x: Item) => x.panel === name || (name === "tasks" && (x.kind === "task" || x.action === "promote")) || (name === "plans" && x.kind === "plan")
    || (name === "capture" && (x.kind === "capture" || x.kind === "file"));
  let there = new Set(ops().filter(mine).map((x) => x.id));
  $effect(() => onArrived((x, out) => {
    there.delete(x.id);
    if (x.panel === name || (x.kind === "task" && name === "tasks") || (x.kind === "plan" && name === "plans")) { if (out && !out.name) take(++asked, out); else reload(); }
    else if (mine(x)) reload();
  }));
  $effect(() => onQueue(() => {
    const now = new Set(ops().filter(mine).map((x) => x.id)), left = [...there].some((id) => !now.has(id));
    there = now;
    draw();
    if (left) queueMicrotask(reload);  // another tab sent it
  }));
  /** A change of this panel (see change); refused: the data is asked for again. */
  async function send(action: string, body: any, label: string, more: { id?: string; form?: Item["form"] } = {}): Promise<any> {
    const out = await change(name, action, body, label, more);
    if (!out) await reload();
    return out;
  }
  reload();
  // live: loaded again when the tab is looked at after a while (not a screen that would lose its place)
  if (live) $effect(() => { window.addEventListener(SHOWN, reload); return () => window.removeEventListener(SHOWN, reload); });
  return { get data() { return state.data; }, set data(v) { take(++asked, v); }, get error() { return state.error; },
    get loading() { return state.loading; }, reload, send };
}
