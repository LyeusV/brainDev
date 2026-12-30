// The list a screen has at the right edge of a wide window (the sessions of Agents). Its button stands in the page's header, at the
// right end over the list, as the main menu's stands at the left end over the menu: neither moves with what the screen shows.
import { recall, remember } from "./settings.svelte";

export type Aside = { name: string; open: boolean; turn: () => void };
/** The one of the screen that is shown; null: it has none. */
export const aside = $state<{ now: Aside | null }>({ now: null });

export const WIDTH = 280, LEAST = 220, MOST = 560;
/** What fits: between LEAST and MOST, and the screen keeps more than half of the window. */
export const fitting = (width: number, room: number): number => Math.round(Math.max(LEAST, Math.min(width, MOST, room * 0.45)));

/** The width the user gave a list, kept on this device. */
export class Width {
  at = $state(WIDTH);
  private name: string;
  constructor(name: string) { this.name = name; this.at = Number(recall(name)) || WIDTH; }
  put(width: number): void { this.at = fitting(width, window.innerWidth); }
  keep(): void { remember(this.name, String(this.at)); }
}
