// Which panel is open (the URL hash: #notes, #notes/projects/x.md) and app-wide status from /api/status.
import { untrack } from "svelte";
import { openLayer, leaveLayers, type Close } from "./layers";

export type Status = { brain: string; title: string; version: string; readOnly: boolean; mode: "local" | "server"; user: string;
  idleMinutes: number; panels: string[]; csrf: string };

export const nav = $state({ panel: "overview", arg: "", status: null as Status | null });

export function go(panel: string, arg = ""): void {
  const hash = "#" + panel + (arg ? "/" + arg : "");
  if (leaveLayers()) history.replaceState(null, "", hash);  // from inside a popup: Back skips the popup
  else if (location.hash !== hash) history.pushState(null, "", hash);
  nav.panel = panel;
  nav.arg = arg;
}

export function fromHash(): void {
  const raw = decodeURIComponent(location.hash.slice(1));
  const [panel, ...rest] = raw.split("/");
  nav.panel = panel || "overview";
  nav.arg = rest.join("/");
}

// In a component: while isOpen(), the browser's Back button calls close() instead of leaving the page.
export function backCloses(isOpen: () => boolean, close: Close): void {
  $effect(() => { if (isOpen()) return untrack(() => openLayer(close)); });
}
