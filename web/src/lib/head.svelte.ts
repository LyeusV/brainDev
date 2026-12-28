// The header makes room while the page is scrolled down, and is back after a little scrolling up. high: far enough down for "to the top".
export const head = $state({ hidden: false, high: false });

export function watchHead(stays: () => boolean): () => void {
  let last = window.scrollY, up = 0;
  const look = () => {
    const at = Math.max(0, Math.min(window.scrollY, document.documentElement.scrollHeight - window.innerHeight)), step = at - last;  // no springing at the ends (iOS)
    last = at;
    up = step < 0 ? up - step : step > 0 ? 0 : up;
    const hidden = !stays() && at > 80 && (step > 0 ? true : up > 40 ? false : head.hidden);
    if (hidden !== head.hidden) head.hidden = hidden;
    if (at > 400 !== head.high) head.high = at > 400;
  };
  window.addEventListener("scroll", look, { passive: true });
  return () => window.removeEventListener("scroll", look);
}
export const toTop = (): void => { window.scrollTo({ top: 0, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); };
