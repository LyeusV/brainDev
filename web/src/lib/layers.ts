// Popups and the browser's Back button (phones): an open popup is a step in the history, so Back closes the popup and
// stays on the page. No Svelte and no DOM here except `history`, so test/layers.test.mts can run it.
export type Close = () => unknown;  // false (or a promise of false): refused, the popup stays open
type Layer = { close: Close };

const layers: Layer[] = [];
let ownBacks = 0;  // Back steps this code made itself: their popstate means nothing

// pos: its place in the history (steps.ts)
const step = () => history.pushState({ layer: layers.length, pos: (history.state?.pos ?? 0) + 1 }, "");

/** Back steps asked for that have not come yet. */
export const owed = (): number => ownBacks;

/** A popup opened. The returned function is called when it closed by itself (its button, Esc, a tap outside). */
export function openLayer(close: Close): () => void {
  const layer = { close };
  layers.push(layer);
  step();
  return () => {
    const at = layers.indexOf(layer);
    if (at < 0) return;  // Back or a page change took its step already
    layers.splice(at, 1);
    ownBacks++;
    history.back();
  };
}

/** popstate: true when it was a popup's step (the page stays), false when the page really changes. */
export function backPressed(): boolean {
  if (ownBacks > 0) { ownBacks--; return true; }
  const top = layers.pop();
  if (!top) return false;
  Promise.resolve(top.close()).then((r) => {
    if (r !== false) return;
    layers.push(top);
    step();
  });
  return true;
}

/** The page changes while a popup is open: true when the new address must take the popup's step (replaceState). */
export function leaveLayers(): boolean {
  return layers.splice(0).length > 0;
}
