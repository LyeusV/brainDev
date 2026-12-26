// Load a panel's data with loading and error state: const p = panel("tasks"); p.data, p.error, p.reload(), p.send(action, body).
import { api, ApiError, later } from "./api";
import { errorText } from "./i18n";
import { show } from "./toast.svelte";
import { view } from "./view";

export const SHOWN = "brain:shown";  // the tab is looked at again after a while, or a new day began (App.svelte)

export function panel<T = any>(name: string, query: () => Record<string, string> = () => ({}), live = true) {
  const state = $state({ data: null as (T & { kept?: number }) | null, error: "", loading: true });
  // Answers may come in another order than they were asked: an older one is never shown over a newer one, nor one that
  // does not know a change that is on its way yet.
  let asked = 0, shown = 0, changing = 0;
  function take(n: number, data: T): boolean {
    if (n <= shown || n < changing) return false;
    shown = n; state.data = data as T & { kept?: number }; state.error = "";
    return true;
  }
  /** The answer to a change. One left out (a newer one is shown, or on its way): did that one know this change? When all
   *  changes are answered, the data is asked for once more. */
  let left = false;
  function settle(n: number, data: T) { if (!take(n, data)) left = true; }
  function tidy() { if (left && !changing) { left = false; reload(); } }
  async function reload() {
    const n = ++asked;
    state.loading = true;
    try {
      const data = await view<T>(name, query());
      if (!data.kept || !state.data || state.data.kept) take(n, data);  // else: what the server gave is newer than what is kept, it stays
      state.error = "";
    } catch (e) {
      if (state.data && e instanceof ApiError && e.code === "network") show(errorText(e), "error");  // what is shown stays
      else state.error = errorText(e);
    } finally {
      state.loading = false;
    }
  }
  /** A change the page shows at once; the answer (the new data) replaces it, a refusal reloads it. null: refused, or no answer
   *  (lost: it may have arrived). undo: takes back what the page showed; the reload may fail too. */
  let lost = false;
  async function send(action: string, body: any, undo: (() => void) | null = null): Promise<any> {
    const n = changing = ++asked, ended = () => { if (changing === n) changing = 0; };
    try {
      const out = await api.act(name, action, body);
      settle(n, out);
      ended();
      tidy();
      return out;
    } catch (err) {
      ended();
      lost = later(err);
      undo?.();
      show(errorText(err), "error");
      await reload();
      return null;
    }
  }
  /** For a change that is sent another way (lib/queue.ts): called when it is sent, gives what takes its answer. */
  function ask(): (data: T) => void {
    const n = ++asked;
    return (data) => { settle(n, data); tidy(); };
  }
  reload();
  // live: loaded again when the tab is looked at after a while (not a screen that would lose its place)
  if (live) $effect(() => { window.addEventListener(SHOWN, reload); return () => window.removeEventListener(SHOWN, reload); });
  return { get data() { return state.data; }, set data(v) { shown = ++asked; state.data = v; }, get error() { return state.error; },
    get loading() { return state.loading; }, get lost() { return lost; }, reload, send, ask };
}
