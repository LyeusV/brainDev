// One short message at the bottom of the page.
export const toast = $state({ message: "", kind: "info" as "info" | "error" | "ok" });
let timer = 0;
export function show(message: string, kind: "info" | "error" | "ok" = "info"): void {
  toast.message = message;
  toast.kind = kind;
  clearTimeout(timer);
  timer = window.setTimeout(() => { toast.message = ""; }, kind === "error" ? 7000 : 4000);
}
