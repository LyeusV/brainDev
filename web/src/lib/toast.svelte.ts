// One short message at the bottom of the page, optionally with one action (Undo).
type Action = { label: string; run: () => void };
export const toast = $state({ message: "", kind: "info" as "info" | "error" | "ok", action: null as Action | null });
let timer = 0;
export function show(message: string, kind: "info" | "error" | "ok" = "info", action: Action | null = null): void {
  toast.message = message;
  toast.kind = kind;
  toast.action = action;
  clearTimeout(timer);
  timer = window.setTimeout(() => { toast.message = ""; toast.action = null; }, action ? 8000 : kind === "error" ? 7000 : 4000);
}
export function act(): void {
  const a = toast.action;
  toast.message = "";
  toast.action = null;
  a?.run();
}