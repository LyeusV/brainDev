// A finger that goes to the right anywhere in the chat pulls the list of sessions in, one to the left pushes it out. Not from the very edge
// (that is the phone's own Back), not where something scrolls sideways that way, not over a chosen text.
export type Pull = { open: () => boolean; pull: (part: number | null) => void; done: (open: boolean) => void; width: () => number };
const EDGE = 24;

export function swipe(node: HTMLElement, on: Pull) {
  let x = 0, y = 0, at = 0, how: "" | "asks" | "pulls" = "", was = false;
  const sideways = (from: EventTarget | null, right: boolean): boolean => {
    for (let e = from as HTMLElement | null; e && e !== node; e = e.parentElement)
      if (e.matches?.("textarea, input, select") || (e.scrollWidth > e.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(e).overflowX) && (right ? e.scrollLeft > 1 : e.scrollLeft < e.scrollWidth - e.clientWidth - 1))) return true;
    return false;
  };
  const start = (e: TouchEvent) => {
    const t = e.touches[0];
    how = ""; was = on.open();
    if (e.touches.length > 1 || (!was && (t.clientX < EDGE || t.clientX > window.innerWidth - EDGE)) || !getSelection()?.isCollapsed) return;
    x = t.clientX; y = t.clientY; at = e.timeStamp; how = "asks";
  };
  const move = (e: TouchEvent) => {
    if (!how) return;
    const t = e.touches[0], dx = t.clientX - x, dy = t.clientY - y;
    if (how === "asks") {
      if (Math.abs(dy) > 10 && Math.abs(dy) * 1.5 > Math.abs(dx)) { how = ""; return; }
      if (Math.abs(dx) < 14) return;
      if (e.touches.length > 1 || dx > 0 === was || sideways(e.target, dx > 0) || !getSelection()?.isCollapsed) { how = ""; return; }
      how = "pulls";
    }
    if (e.cancelable) e.preventDefault();
    on.pull(Math.max(0, Math.min(1, (was ? 1 : 0) + dx / on.width())));
  };
  const end = (e: TouchEvent) => {
    if (how === "pulls") {
      const dx = (e.changedTouches[0]?.clientX ?? x) - x, fast = Math.abs(dx) / Math.max(1, e.timeStamp - at) > 0.4;
      on.pull(null);
      on.done(e.type === "touchcancel" ? was : fast || Math.abs(dx) > on.width() / 3 ? dx > 0 : was);
    }
    how = "";
  };
  node.addEventListener("touchstart", start, { passive: true });
  node.addEventListener("touchmove", move, { passive: false });
  node.addEventListener("touchend", end); node.addEventListener("touchcancel", end);
  return { destroy() { node.removeEventListener("touchstart", start); node.removeEventListener("touchmove", move); node.removeEventListener("touchend", end); node.removeEventListener("touchcancel", end); } };
}
