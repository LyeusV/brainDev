// Where the chat stands: it follows the end only while the user is there, and each session is found again where it was left.
import { get, ours, set } from "../../lib/browser";

type Spot = { key: string; off: number; end: boolean; last: string };
const KEY = (id: string) => ours("agentAt." + id);

export class Place {
  end = $state(true);  // at the end: it goes along with what comes
  #box: HTMLElement | undefined; #id = ""; #set = -1; #finger = false; #want: Spot | null = null; #now: Spot | null = null; #timer = 0; #glide = 0;

  /** For an $effect: this box shows this session until the returned function runs. */
  watch(box: HTMLElement, id: string, loading: () => boolean): () => void {
    this.#box = box; this.#id = id; this.#set = -1; this.#now = null; this.#finger = false;
    try { this.#want = id ? JSON.parse(get(KEY(id)) ?? "null") : null; } catch { this.#want = null; }
    this.end = !this.#want;
    const settle = () => this.settle(loading()), stop = () => { if (this.#glide) { this.#halt(); this.end = this.#left() <= 3; } }, down = () => { this.#finger = true; stop(); }, up = () => { this.#finger = false; settle(); };
    const seen = new ResizeObserver(settle);
    seen.observe(box);
    for (const x of box.children) seen.observe(x);
    box.addEventListener("scroll", this.#scrolled, { passive: true });
    box.addEventListener("touchstart", down, { passive: true }); box.addEventListener("wheel", stop, { passive: true });
    box.addEventListener("touchend", up); box.addEventListener("touchcancel", up);
    window.addEventListener("pagehide", this.#save);
    return () => {
      this.#halt(); seen.disconnect(); clearTimeout(this.#timer); this.#save();
      box.removeEventListener("scroll", this.#scrolled); box.removeEventListener("touchstart", down); box.removeEventListener("wheel", stop);
      box.removeEventListener("touchend", up); box.removeEventListener("touchcancel", up);
      window.removeEventListener("pagehide", this.#save);
      this.#box = undefined;
    };
  }
  /** Down to the end, seen on its way; what comes meanwhile only moves the end. A finger or the wheel stops it. */
  toEnd(): void {
    const box = this.#box;
    this.#halt(); this.#want = null; this.end = true;
    if (!box || this.#left() <= 3 || matchMedia("(prefers-reduced-motion: reduce)").matches) return this.settle(false);
    const from = box.scrollTop, began = performance.now(), takes = Math.min(550, 250 + this.#left() / 8);
    const step = (now: number) => {
      const part = Math.min(1, Math.max(0, now - began) / takes);
      if (part === 1) { this.#glide = 0; return this.settle(false); }
      this.#go(from + (this.#end() - from) * (1 - (1 - part) ** 3));
      this.#glide = requestAnimationFrame(step);
    };
    this.#glide = requestAnimationFrame(step);
  }
  #halt(): void { cancelAnimationFrame(this.#glide); this.#glide = 0; }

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
    if (!this.end || this.#finger || this.#glide) return;
    this.#go(this.#end());
    this.#note();
  }
  #end(): number {
    const box = this.#box!, ask = box.querySelector<HTMLElement>(".ask.open"), end = box.scrollHeight - box.clientHeight;
    return ask ? Math.min(end, ask.offsetTop - box.offsetTop - 8) : end;  // a long question from its beginning
  }
  #items = () => [...this.#box!.querySelectorAll<HTMLElement>("[data-key]")];
  #left = () => this.#box!.scrollHeight - this.#box!.clientHeight - this.#box!.scrollTop;
  #go(top: number): void { this.#box!.scrollTop = Math.max(0, top); this.#set = this.#box!.scrollTop; }
  #scrolled = () => {
    if (!this.#box || Math.abs(this.#box.scrollTop - this.#set) < 1.5) return;  // its own
    this.#halt(); this.#set = -1; this.#want = null;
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
