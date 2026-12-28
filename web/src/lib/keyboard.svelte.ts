// The keyboard of a phone. The page gets smaller with it (index.html, interactive-widget); where a browser does not do that (iOS), --viewH
// says how much is left. open: a text is being written and the keyboard takes its room, so the bottom menu makes way.
export const keyboard = $state({ open: false });

export function watchKeyboard(): () => void {
  const view = window.visualViewport, coarse = window.matchMedia("(pointer: coarse)"), tall = new Map<number, number>();  // the most seen, by width
  const writes = () => { const x = document.activeElement as HTMLElement | null; return !!x && (x.isContentEditable || x.matches("textarea, input:not([type=checkbox], [type=radio], [type=button], [type=file])")); };
  let timer = 0;
  const look = () => {
    const wide = window.innerWidth, high = Math.round(view && Math.abs(view.scale - 1) < 0.01 ? view.height : window.innerHeight);
    tall.set(wide, Math.max(tall.get(wide) ?? 0, high));
    const small = coarse.matches && high < tall.get(wide)! - 120, now = small && (writes() || keyboard.open);  // it goes a moment after the text is left
    if (now !== keyboard.open) keyboard.open = now;
    clearTimeout(timer);
    if (now && !writes()) timer = window.setTimeout(() => { if (!writes()) keyboard.open = false; }, 700);
    if (high < window.innerHeight - 1) document.documentElement.style.setProperty("--viewH", `${high}px`);
    else document.documentElement.style.removeProperty("--viewH");
  };
  const soon = () => { setTimeout(look); };  // a focus may change while the page is being drawn
  look();
  const all: [EventTarget, string][] = [[window, "resize"], [document, "focusin"], [document, "focusout"], ...(view ? [[view, "resize"] as [EventTarget, string]] : [])];
  for (const [at, what] of all) at.addEventListener(what, soon);
  return () => { for (const [at, what] of all) at.removeEventListener(what, soon); };
}
