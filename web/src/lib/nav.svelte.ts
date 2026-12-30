// Which panel is open (the URL hash: #notes, #notes/projects/x.md) and app-wide status from /api/status.
import { untrack } from "svelte";
import { toHash, readHash } from "./hash";
import { openLayer, type Close } from "./layers";
import { begin, move, moving } from "./steps";

export type Status = { brain: string; brainId: string; title: string; version: string; newer?: string; readOnly: boolean; mode: "local" | "server"; user: string;
  idleMinutes: number; panels: string[]; off?: string[]; csrf: string };

/** offline: the page came from this device (sw.js) and the server does not answer. kept: when what this device keeps to read
 *  (offline.ts) was fetched, while it is shown; 0: nothing is kept. */
export const nav = $state({ panel: "overview", arg: "", status: null as Status | null, offline: false, kept: 0 });

/** A phone's width (App.svelte's bottom menu) or the installed app on a phone: Back works as in an app (steps.ts). */
const phone = window.matchMedia("(max-width: 860px)");

export function go(panel: string, arg = ""): void {
  move(toHash(panel, arg), location.hash, phone.matches);
  nav.panel = panel;
  nav.arg = arg;
}

export function firstStep(): void { begin(location.hash, phone.matches); }

export function fromHash(): void {
  if (moving()) return;  // the address on the way is not one to show
  Object.assign(nav, readHash(location.hash));
}

// In a component: while isOpen(), the browser's Back button calls close() instead of leaving the page.
export function backCloses(isOpen: () => boolean, close: Close): void {
  const open = $derived(isOpen());  // only the change counts: a step anew at each letter would walk back through the pages
  $effect(() => { if (open) return untrack(() => openLayer(close)); });
}
