// Reads a note or an answer aloud with the voice of this device. Only a voice that works on the device itself: with others the browser
// would send the text to a company's server. The screen stays on meanwhile: many phones fall silent when it goes off.
import { t } from "./i18n";
import { settings } from "./settings.svelte";
import { show } from "./toast.svelte";
import { languageOf, spoken } from "./words";

export const aloud = $state({ key: "", title: "" });
export const canSpeak = typeof speechSynthesis !== "undefined" && typeof SpeechSynthesisUtterance !== "undefined";
let run = 0, light: { release: () => Promise<void> } | null = null;

/** The voices of a browser come a moment after they are asked for. */
async function voices(): Promise<SpeechSynthesisVoice[]> {
  for (let n = 0; n < 15 && !speechSynthesis.getVoices().length; n++) await new Promise((done) => setTimeout(done, 100));
  return speechSynthesis.getVoices();
}
async function keepLight(mine: number): Promise<void> {
  if (mine !== run || document.visibilityState !== "visible") return;
  try {
    const got = await (navigator as any).wakeLock?.request("screen");
    if (mine === run && aloud.key) light = got ?? null; else got?.release();
  } catch { /* the phone saves its battery */ }
}
const seen = (): void => { if (aloud.key) keepLight(run); };  // the browser takes it back when the page is hidden

export function hush(): void {
  run++;
  aloud.key = aloud.title = "";
  if (canSpeak) speechSynthesis.cancel();
  document.removeEventListener("visibilitychange", seen);
  light?.release().catch(() => {});
  light = null;
}
/** key: what is read, so its own button can stop it. */
export async function read(key: string, title: string, text: string): Promise<void> {
  hush();
  const mine = run, pieces = spoken(text), lang = languageOf(pieces.join(" "), settings.lang);
  if (!pieces.length) { show(t("aloud.nothing")); return; }
  aloud.key = key; aloud.title = title;
  speechSynthesis.speak(new SpeechSynthesisUtterance(""));  // some phones speak only when the touch itself began it
  const all = await voices();
  if (mine !== run) return;
  const voice = all.filter((v) => v.localService && v.lang.toLowerCase().startsWith(lang)).sort((a, b) => Number(b.default) - Number(a.default))[0];
  if (!voice) { hush(); show(t("aloud.noVoice." + lang), "error"); return; }
  document.addEventListener("visibilitychange", seen);
  keepLight(mine);
  const next = (n: number): void => {
    if (mine !== run) return;
    if (n >= pieces.length) { hush(); return; }
    const said = new SpeechSynthesisUtterance(pieces[n]);
    said.voice = voice; said.lang = voice.lang;
    said.onend = () => next(n + 1);
    said.onerror = () => { if (mine === run) { hush(); show(t("aloud.failed"), "error"); } };
    speechSynthesis.speak(said);
  };
  next(0);
}
window.addEventListener("pagehide", hush);
