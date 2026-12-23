// The editor (CodeMirror, the biggest part of the page) loads once, on first need; Notes starts it early.
let loading: Promise<any> | null = null;
export function loadEditor(): Promise<any> {
  loading ??= import("../components/Editor.svelte").then((m) => m.default);
  loading.catch(() => { loading = null; });  // no connection for a moment: the next one that needs it asks again
  return loading;
}
