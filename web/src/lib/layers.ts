// Popups and the browser's Back button (phones): an open popup is a step in the history, so Back closes the popup and
// stays on the page. No Svelte and no DOM here except `history`, so test/layers.test.mts can run it.
export type Close = () => unknown;  // false (or a promise of false): refused, the popup stays open
type Layer = { close: Close };

const layers: Layer[] = [];
let held = 0;  // steps of popups in the history, without the one on its way back
let going = false;  // a Back step this code made itself is on its way: its popstate means nothing

// pos: its place in the history (steps.ts)
const step = () => history.pushState({ layer: held + 1, pos: (history.state?.pos ?? 0) + 1 }, "");

/** As many steps as open popups. One Back at a time, and no new step before it came: a step added meanwhile would get lost in the browser,
 *  and the next Back would leave the page (a phone's keyboard empties the text box for a moment when it corrects the first word). */
function settle(): void {
  if (going) return;
  while (held < layers.length) { step(); held++; }
  if (held > layers.length) { held--; going = true; history.back(); }
}

/** Steps that are still to be taken back. */
export const owed = (): number => (going ? 1 : 0) + Math.max(0, held - layers.length);

/** A popup opened. The returned function is called when it closed by itself (its button, Esc, a tap outside). */
export function openLayer(close: Close): () => void {
  const layer = { close };
  layers.push(layer);
  settle();
  return () => {
    const at = layers.indexOf(layer);
    if (at < 0) return;  // Back or a page change took its step already
    layers.splice(at, 1);
    settle();
  };
}

/** popstate: true when it was a popup's step (the page stays), false when the page really changes. */
export function backPressed(): boolean {
  if (going) { going = false; settle(); return true; }
  const top = layers.pop();
  if (!top) return false;
  held--;
  Promise.resolve(top.close()).then((r) => {
    if (r !== false) return;
    layers.push(top);
    settle();
  });
  return true;
}

/** The page changes while a popup is open: true when the new address must take the popup's step (replaceState). */
export function leaveLayers(): boolean {
  layers.length = 0;
  const had = held > 0;
  held = 0;
  return had;
}
