// The browser's Back button. On a wide screen every page is a step, as on any site. On a phone, as in an app: Back goes
// from a note to its screen, from a screen to Overview, from Overview out; going from screen to screen adds no step.
// An agent's session has the list of sessions below it, wherever it was opened from; one session takes the place of the other.
// Each step carries its place in the history (pos). No Svelte here, so test/steps.test.mts can run it.
import { leaveLayers, owed } from "./layers";

type Waiting = { hash: string; next?: string; timer: ReturnType<typeof setTimeout> };
let waiting: Waiting | null = null;  // steps are being taken back; their popstate puts this address there

const at = (): number => Math.max(0, (history.state?.pos ?? 0) - owed());
const put = (hash: string, pos: number) => history.replaceState({ pos }, "", hash);
const add = (hash: string) => history.pushState({ pos: at() + 1 }, "", hash);
const isOverview = (hash: string) => !hash || hash === "#overview";

/** Open the address `hash`; `here` is the one shown now. */
export function move(hash: string, here: string, phone: boolean): void {
  if (waiting) { waiting.next = hash; return; }
  const popup = leaveLayers();  // from inside a popup: the page takes its step, Back skips the popup
  if (!popup && hash === here) return;
  if (!phone) { popup ? put(hash, at()) : add(hash); return; }
  const inList = /^#agent\//.test(hash), list = "#agent";
  if (inList && !here.startsWith(list)) {
    if (at() > 1) { waiting = { hash: list, next: hash, timer: setTimeout(landed, 700) }; history.go(1 - at()); return; }
    at() ? put(list, 1) : add(list);
    add(hash);
    return;
  }
  const pos = at(), target = inList ? 2 : isOverview(hash) ? 0 : !hash.includes("/") ? 1 : popup ? Math.max(pos, 1) : pos + 1;
  if (target > pos) add(hash);
  else if (target === pos) put(hash, pos);
  else {
    waiting = { hash, timer: setTimeout(landed, 700) };  // no answer (the browser has fewer steps): the address changes where it is
    history.go(target - pos);
  }
}

/** popstate: true when it was a step taken back by move(). */
export function landed(): boolean {
  if (!waiting) return false;
  const { hash, next, timer } = waiting;
  clearTimeout(timer);
  waiting = null;
  put(hash, at());
  if (next !== undefined) move(next, hash, true);
  return true;
}

export const moving = (): boolean => !!waiting;

/** At start: the page's own step gets its place; on a phone Overview is put below any other screen. */
export function begin(hash: string, phone: boolean): void {
  if (history.state?.pos !== undefined) return;  // a reload
  if (!phone || isOverview(hash)) { history.replaceState({ pos: 0 }, ""); return; }
  put("#overview", 0);
  if (/^#agent\//.test(hash)) add("#agent");
  add(hash);
}
