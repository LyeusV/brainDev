// Per-device settings (this browser only): theme and language. Nothing here reaches the brain.
import { applyTheme } from "./colors";

type ThemeChoice = "system" | "light" | "dark";
type Lang = "tr" | "en";

function read(key: string): string | null {
  try { return localStorage.getItem("brainWeb." + key); } catch { return null; }
}
function write(key: string, value: string): void {
  try { localStorage.setItem("brainWeb." + key, value); } catch { /* private mode */ }
}

const savedLang = read("lang");
const savedTheme = read("theme");

export const settings = $state({
  lang: (savedLang === "tr" || savedLang === "en" ? savedLang : navigator.language.toLowerCase().startsWith("tr") ? "tr" : "en") as Lang,
  theme: (savedTheme === "light" || savedTheme === "dark" ? savedTheme : "system") as ThemeChoice,
});

const media = window.matchMedia("(prefers-color-scheme: dark)");

export function effectiveTheme(): "light" | "dark" {
  return settings.theme === "system" ? (media.matches ? "dark" : "light") : settings.theme;
}

export function initTheme(): void {
  applyTheme(effectiveTheme());
  media.addEventListener("change", () => { if (settings.theme === "system") applyTheme(effectiveTheme()); });
}

export function toggleTheme(): void {
  settings.theme = effectiveTheme() === "dark" ? "light" : "dark";
  write("theme", settings.theme);
  applyTheme(effectiveTheme());
}

export function setTheme(choice: ThemeChoice): void {
  settings.theme = choice;
  write("theme", choice);
  applyTheme(effectiveTheme());
}

export function setLang(value: Lang): void {
  settings.lang = value;
  write("lang", value);
  document.documentElement.lang = value;
}

export function toggleLang(): void {
  settings.lang = settings.lang === "tr" ? "en" : "tr";
  write("lang", settings.lang);
  document.documentElement.lang = settings.lang;
}

export function remember(key: string, value: string): void { write(key, value); }
export function recall(key: string): string | null { return read(key); }
