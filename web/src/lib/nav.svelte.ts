// Which panel is open (the URL hash: #notes, #notes/projects/x.md) and app-wide status from /api/status.
import { untrack } from "svelte";
import { toHash, readHash } from "./hash";
import { openLayer, leaveLayers, type Close } from "./layers";

export type Status = { brain: string; brainId: string; title: string; version: string; readOnly: boolean; mode: "local" | "server"; user: string;
  idleMinutes: number; panels: string[]; csrf: string };

/** offline: the page came from this device (sw.js) and the server does not answer. kept: when what this device keeps to read
 *  (offline.ts) was fetched, while it is shown; 0: nothing is kept. */
export const nav = $state({ panel: "overview", arg: "", status: null as Status | null, offline: false, kept: 0 });

export function go(panel: string, arg = ""): void {
  const hash = toHash(panel, arg);
  if (leaveLayers()) history.replaceState(null, "", hash);  // from inside a popup: Back skips the popup
  else if (location.hash !== hash) history.pushState(null, "", hash);
  nav.panel = panel;
  nav.arg = arg;
}

export function fromHash(): void {
  Object.assign(nav, readHash(location.hash));
}

// In a component: while isOpen(), the browser's Back button calls close() instead of leaving the page.
export function backCloses(isOpen: () => boolean, close: Close): void {
  $effect(() => { if (isOpen()) return untrack(() => openLayer(close)); });
}
