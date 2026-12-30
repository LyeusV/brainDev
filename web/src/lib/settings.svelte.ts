// Per-device settings (this browser only): theme, light or dark, and language. Nothing here reaches the brain.
import { applyTheme, isTheme, type Theme } from "./colors";

type ThemeChoice = "system" | "light" | "dark";
type Lang = "tr" | "en";

function read(key: string): string | null {
  try { return localStorage.getItem("brainWeb." + key); } catch { return null; }
}
function write(key: string, value: string): void {
  try { localStorage.setItem("brainWeb." + key, value); } catch { /* private mode */ }
}

const savedLang = read("lang");
const savedTheme = read("theme"), savedColors = read("colors");

export const settings = $state({
  lang: (savedLang === "tr" || savedLang === "en" ? savedLang : navigator.language.toLowerCase().startsWith("tr") ? "tr" : "en") as Lang,
  theme: (savedTheme === "light" || savedTheme === "dark" ? savedTheme : "system") as ThemeChoice,
  colors: (isTheme(savedColors) ? savedColors : "purple") as Theme,
  floats: read("menuFloats") === "1",  // a phone's menu as one floating bar with everything in it: a trial, off at first
});

const media = window.matchMedia("(prefers-color-scheme: dark)");

export function effectiveTheme(): "light" | "dark" {
  return settings.theme === "system" ? (media.matches ? "dark" : "light") : settings.theme;
}

const apply = (): void => applyTheme(settings.colors, effectiveTheme());
export function initTheme(): void {
  apply();
  media.addEventListener("change", () => { if (settings.theme === "system") apply(); });
}

export function setTheme(choice: ThemeChoice): void {
  settings.theme = choice;
  write("theme", choice);
  apply();
}

export function setColors(name: Theme): void {
  settings.colors = name;
  write("colors", name);
  apply();
}

export function setFloats(on: boolean): void {
  settings.floats = on;
  write("menuFloats", on ? "1" : "0");
}

export function setLang(value: Lang): void {
  settings.lang = value;
  write("lang", value);
  document.documentElement.lang = value;
}

export function remember(key: string, value: string): void { write(key, value); }
export function recall(key: string): string | null { return read(key); }
