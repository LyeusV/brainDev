// The editor (CodeMirror, the biggest part of the page) loads once, on first need; Notes starts it early.
let loading: Promise<any> | null = null;
export function loadEditor(): Promise<any> {
  loading ??= import("../components/Editor.svelte").then((m) => m.default);
  return loading;
}
