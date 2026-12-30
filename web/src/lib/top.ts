/** Where a screen that fills the window begins (px from the top of the page), again whenever a line above it comes or goes. */
export function watchTop(node: HTMLElement, put: (top: number) => void): () => void {
  const seen = new ResizeObserver(() => put(Math.round(node.getBoundingClientRect().top + window.scrollY)));
  seen.observe(node.parentElement!);
  return () => seen.disconnect();
}
