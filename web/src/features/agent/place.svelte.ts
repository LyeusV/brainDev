// Where the chat stands: it follows the end only while the user is there, and each session is found again where it was left.
import { get, ours, set } from "../../lib/browser";

type Spot = { key: string; off: number; end: boolean; last: string };
const KEY = (id: string) => ours("agentAt." + id);

export class Place {
  end = $state(true);  // at the end: it goes along with what comes
  #box: HTMLElement | undefined; #id = ""; #set = -1; #finger = false; #want: Spot | null = null; #now: Spot | null = null; #timer = 0;

  /** For an $effect: this box shows this session until the returned function runs. */
  watch(box: HTMLElement, id: string, loading: () => boolean): () => void {
    this.#box = box; this.#id = id; this.#set = -1; this.#now = null; this.#finger = false;
    try { this.#want = id ? JSON.parse(get(KEY(id)) ?? "null") : null; } catch { this.#want = null; }
    this.end = !this.#want;
    const settle = () => this.settle(loading()), down = () => { this.#finger = true; }, up = () => { this.#finger = false; settle(); };
    const seen = new ResizeObserver(settle);
    seen.observe(box);
    for (const x of box.children) seen.observe(x);
    box.addEventListener("scroll", this.#scrolled, { passive: true });
    box.addEventListener("touchstart", down, { passive: true });
    box.addEventListener("touchend", up); box.addEventListener("touchcancel", up);
    window.addEventListener("pagehide", this.#save);
    return () => {
      seen.disconnect(); clearTimeout(this.#timer); this.#save();
      box.removeEventListener("scroll", this.#scrolled); box.removeEventListener("touchstart", down);
      box.removeEventListener("touchend", up); box.removeEventListener("touchcancel", up);
      window.removeEventListener("pagehide", this.#save);
      this.#box = undefined;
    };
  }
  toEnd(): void { this.#want = null; this.end = true; this.settle(false); }

  /** Something changed its size, or came. */
  settle(loading: boolean): void {
    const box = this.#box;
    if (!box) return;
    if (this.#want) {
      const all = this.#items(), want = this.#want;
      if (!all.length) return;
      if (want.end && all[all.length - 1].dataset.key === want.last && !loading) { this.#want = null; this.end = true; }  // nothing new since: at the end again
      else {
        const it = all.find((x) => x.dataset.key === want.key) ?? (loading ? undefined : [...all].reverse().find((x) => Number(x.dataset.key) <= Number(want.key)) ?? all[0]);
        if (it) this.#go(it.offsetTop - box.offsetTop + want.off);
        if (!loading) { this.#want = null; this.end = this.#left() <= 3; this.#note(); }
        return;
      }
    }
    if (!this.end || this.#finger) return;
    const ask = box.querySelector<HTMLElement>(".ask.open"), end = box.scrollHeight - box.clientHeight;
    this.#go(ask ? Math.min(end, ask.offsetTop - box.offsetTop - 8) : end);  // a long question from its beginning
    this.#note();
  }
  #items = () => [...this.#box!.querySelectorAll<HTMLElement>("[data-key]")];
  #left = () => this.#box!.scrollHeight - this.#box!.clientHeight - this.#box!.scrollTop;
  #go(top: number): void { this.#box!.scrollTop = Math.max(0, top); this.#set = this.#box!.scrollTop; }
  #scrolled = () => {
    if (!this.#box || Math.abs(this.#box.scrollTop - this.#set) < 1.5) return;  // its own
    this.#set = -1; this.#want = null;
    this.end = this.#left() <= 3;
    this.#note();
  };
  #note(): void {
    const box = this.#box!, all = this.#items(), top = box.scrollTop + box.offsetTop;
    let low = 0, high = all.length - 1;
    while (low < high) { const mid = (low + high) >> 1; if (all[mid].offsetTop + all[mid].offsetHeight > top) high = mid; else low = mid + 1; }
    if (!all.length) return;
    this.#now = { key: all[low].dataset.key!, off: Math.round(top - all[low].offsetTop), end: this.end, last: all[all.length - 1].dataset.key! };
    clearTimeout(this.#timer);
    this.#timer = window.setTimeout(this.#save, 400);
  }
  #save = () => { if (this.#id && this.#now) set(KEY(this.#id), JSON.stringify(this.#now)); };
}
