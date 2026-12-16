// Load a panel's data with loading and error state: const p = panel("tasks"); p.data, p.error, p.reload().
import { api } from "./api";
import { errorText } from "./i18n";

export function panel<T = any>(name: string, query: () => Record<string, string> = () => ({})) {
  const state = $state({ data: null as T | null, error: "", loading: true });
  async function reload() {
    state.loading = true;
    try {
      state.data = await api.panel<T>(name, query());
      state.error = "";
    } catch (e) {
      state.error = errorText(e);
    } finally {
      state.loading = false;
    }
  }
  reload();
  return { get data() { return state.data; }, set data(v) { state.data = v; }, get error() { return state.error; },
    get loading() { return state.loading; }, reload };
}
