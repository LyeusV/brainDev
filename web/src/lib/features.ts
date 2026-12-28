// The parts the user switches on (`brain feature on`): each is a folder in src/features/ with an index.ts. Deleted, the rest still
// builds and works. A part is shown while the server names its panel (status.panels).
import type { Component } from "svelte";
import { addTexts, type Texts } from "./i18n";
import { keepScreen } from "./follow";
import { addOverlay, type Op } from "./overlay";
import type { Shared } from "./share";

export type Feature = {
  panel: string;
  texts: { en: Texts; tr: Texts };
  settings?: Component;  // its section on the Settings screen
  view?: Component;  // a screen of its own, with its place in the menu
  icon?: string;
  share?: Component<{ take: () => Shared }>;  // under Capture: what is in its form may go there instead
  list?: string;  // kept for use without a connection; the name of the list in its answers
  overlay?: (data: any, ops: Op[]) => any;  // what waits to be sent, on its answer
  /** The server answered (each time it comes back too). on: the part is on; false: nothing of it may stay in this browser. */
  start?: (on: boolean, csrf: string) => Promise<void>;
  order?: number;
};
const found = import.meta.glob<{ default: Feature }>("../features/*/index.ts", { eager: true });
export const FEATURES: Feature[] = Object.values(found).map((m) => m.default).sort((a, b) => (a.order ?? 9) - (b.order ?? 9));
for (const f of FEATURES) {
  addTexts(f.texts);
  if (f.list) keepScreen(f.panel, f.list);
  if (f.overlay) addOverlay(f.panel, f.overlay);
}

let last = "", running: Promise<void> = Promise.resolve();
/** The parts have said hello to the server: their screens can be asked for. */
export const started = (): Promise<void> => running;
/** One after the other: a later one may build on the one before (notifications on the device's key). */
export function startFeatures(panels: string[], csrf: string): Promise<void> {
  return (running = running.then(() => start(panels, csrf)));
}
async function start(panels: string[], csrf: string): Promise<void> {
  const now = panels.join() + csrf;
  if (now === last) return;
  last = now;
  for (const f of FEATURES) await f.start?.(panels.includes(f.panel), csrf).catch(() => { last = ""; });
}
