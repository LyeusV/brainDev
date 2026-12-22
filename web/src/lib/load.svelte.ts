// Load a panel's data with loading and error state: const p = panel("tasks"); p.data, p.error, p.reload().
import { api, ApiError } from "./api";
import { errorText } from "./i18n";
import { show } from "./toast.svelte";

export const SHOWN = "brain:shown";  // the tab is looked at again after a while, or a new day began (App.svelte)

export function panel<T = any>(name: string, query: () => Record<string, string> = () => ({}), live = true) {
  const state = $state({ data: null as T | null, error: "", loading: true });
  async function reload() {
    state.loading = true;
    try {
      state.data = await api.panel<T>(name, query());
      state.error = "";
    } catch (e) {
      if (state.data && e instanceof ApiError && e.code === "network") show(errorText(e), "error");  // what is shown stays
      else state.error = errorText(e);
    } finally {
      state.loading = false;
    }
  }
  reload();
  // live: loaded again when the tab is looked at after a while (not a screen that would lose its place)
  if (live) $effect(() => { window.addEventListener(SHOWN, reload); return () => window.removeEventListener(SHOWN, reload); });
  return { get data() { return state.data; }, set data(v) { state.data = v; }, get error() { return state.error; },
    get loading() { return state.loading; }, reload };
}
