// A finger that goes to the right pulls a drawer in from the left, one to the left pushes it out. One listener for the whole page, so two
// drawers never answer the same finger: a screen's own one (the sessions of Agents) comes first, the main menu over it with the next swipe.
// Not from the very edge (that is the phone's own Back), not where something scrolls sideways that way, not over a chosen text or a popup.
export type Drawer = { open: () => boolean; pull: (part: number | null) => void; done: (open: boolean) => void; width: () => number; usable: () => boolean };
const EDGE = 24, NOT = "textarea, input, select, [contenteditable=true], [role=dialog], .backdrop, .composer .scrim, .large";

let own: Drawer | null = null;  // the open screen's
export function ownDrawer(d: Drawer): () => void { own = d; return () => { if (own === d) own = null; }; }

/** The drawer a swipe moves: to the right the next closed one, to the left the one on top. */
export function drawerFor(right: boolean, menu: Drawer, screen: Drawer | null = own): Drawer | null {
  const first = screen?.usable() ? screen : null;
  if (!menu.usable()) return first && first.open() !== right ? first : null;  // the menu does not come from the side (a wide screen, the floating one)
  if (menu.open()) return right ? null : menu;
  if (right) return first && !first.open() ? first : menu;
  return first?.open() ? first : null;
}

export function swipe(node: HTMLElement, menu: Drawer): () => void {
  let x = 0, y = 0, at = 0, how: "" | "asks" | "pulls" = "", was = false, moved: Drawer | null = null;
  const taken = (from: EventTarget | null, right: boolean): boolean => {
    for (let e = from as HTMLElement | null; e && e !== node; e = e.parentElement) {
      if (e.matches?.(NOT)) return true;
      const css = getComputedStyle(e);
      if (css.touchAction === "none" || (e.scrollWidth > e.clientWidth + 1 && /auto|scroll/.test(css.overflowX) && (right ? e.scrollLeft > 1 : e.scrollLeft < e.scrollWidth - e.clientWidth - 1))) return true;
    }
    return false;
  };
  const letGo = () => { moved?.pull(null); moved = null; how = ""; };
  const start = (e: TouchEvent) => {
    const t = e.touches[0];
    letGo();  // a second finger, or the last one's end never came
    if (e.touches.length > 1 || (window.visualViewport?.scale ?? 1) > 1.01 || !getSelection()?.isCollapsed) return;  // enlarged: the finger moves the page
    x = t.clientX; y = t.clientY; at = e.timeStamp; how = "asks";
  };
  const move = (e: TouchEvent) => {
    if (!how) return;
    const t = e.touches[0], dx = t.clientX - x, dy = t.clientY - y;
    if (how === "asks") {
      if (Math.abs(dy) > 10 && Math.abs(dy) * 1.5 > Math.abs(dx)) { how = ""; return; }
      if (Math.abs(dx) < 14) return;
      const right = dx > 0;
      moved = e.touches.length > 1 || (right && x < EDGE) || taken(e.target, right) || !getSelection()?.isCollapsed ? null : drawerFor(right, menu);
      if (!moved) { how = ""; return; }
      was = !right; how = "pulls";
    }
    if (e.cancelable) e.preventDefault();
    moved!.pull(Math.max(0, Math.min(1, (was ? 1 : 0) + dx / moved!.width())));
  };
  const end = (e: TouchEvent) => {
    const d = moved;
    letGo();
    if (!d) return;
    const dx = (e.changedTouches[0]?.clientX ?? x) - x, fast = Math.abs(dx) / Math.max(1, e.timeStamp - at) > 0.4;
    d.done(e.type === "touchcancel" ? was : fast || Math.abs(dx) > d.width() / 3 ? dx > 0 : was);
  };
  node.addEventListener("touchstart", start, { passive: true });
  node.addEventListener("touchmove", move, { passive: false });
  node.addEventListener("touchend", end); node.addEventListener("touchcancel", end);
  return () => { node.removeEventListener("touchstart", start); node.removeEventListener("touchmove", move); node.removeEventListener("touchend", end); node.removeEventListener("touchcancel", end); };
}
