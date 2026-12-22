// Every color of the web view lives here. Change a value and the whole app follows (light and dark).
// Palette: the user's colors (2026-12-16) and lyeusv.com shades.

export const palette = {
  darkPlum: "#191521",
  white: "#FFFFFF",
  lightLilac: "#F1ECFF",
  deepPurple: "#5B2FD6",
  brightPurple: "#A277FF",
  orange: "#FFB547",
  greyPurple: "#4A4458",
  lavender: "#C9BBF5",
  paleLilac: "#CFC8E2",
  siteViolet: "#6E57E0",
  softViolet: "#C1B6FC",
  night1: "#191627",
  night2: "#211D35",
  night0: "#100E1A",
  mist: "#F2F1F3",
  ash: "#BCBABA",
  night3: "#2A2338",
  violet600: "#6D28D9",
  lilac50: "#F3EEFF",
  lilac300: "#C0A2F1",
  paper: "#F8F7FC",
  night4: "#1A1623",
  purpleHover: "#5F31DE",
  silver: "#DEDDDF",
  red: "#E5484D", // extra: errors only (not in the given palette; change freely)
} as const;

export type Tokens = {
  bg: string; bgAlt: string; surface: string; surfaceStrong: string; border: string; divider: string;
  text: string; textMuted: string; textOnStrong: string; textOnStrongMuted: string;
  primary: string; primaryText: string; primaryHover: string; primarySoft: string; onPrimary: string; accent: string;
  warning: string; danger: string; shadow: string;
};

const p = palette;

export const themes: Record<"light" | "dark", Tokens> = {
  light: {
    bg: p.white, bgAlt: p.paper, surface: p.lightLilac, surfaceStrong: p.darkPlum, border: p.lavender, divider: p.silver,
    text: p.darkPlum, textMuted: p.greyPurple, textOnStrong: p.white, textOnStrongMuted: p.paleLilac,
    primary: p.deepPurple, primaryText: p.deepPurple, primaryHover: p.purpleHover, primarySoft: p.lilac50, onPrimary: p.white, accent: p.brightPurple,
    warning: p.orange, danger: p.red, shadow: "rgba(25, 21, 33, 0.08)",
  },
  dark: {
    bg: p.night0, bgAlt: p.night1, surface: p.night2, surfaceStrong: p.night4, border: p.night3, divider: p.night3,
    text: p.mist, textMuted: p.ash, textOnStrong: p.mist, textOnStrongMuted: p.paleLilac,
    primary: p.siteViolet, primaryText: p.softViolet, primaryHover: p.brightPurple, primarySoft: p.night3, onPrimary: p.white, accent: p.softViolet,
    warning: p.orange, danger: p.red, shadow: "rgba(0, 0, 0, 0.35)",
  },
};

// Graph panel (canvas, so not CSS variables). Folders take folderColors in turn (sorted by name).
export const graphColors: Record<"light" | "dark", { node: string; ghost: string; link: string; linkActive: string;
  label: string; folders: string[] }> = {
  light: { node: p.greyPurple, ghost: p.silver, link: p.lavender, linkActive: p.deepPurple, label: p.darkPlum,
    folders: [p.deepPurple, p.orange, "#2E9E6B", "#D6457A", "#2F80C9", p.brightPurple, "#B7791F", "#0F9AA8"] },
  dark: { node: p.ash, ghost: p.greyPurple, link: p.greyPurple, linkActive: p.brightPurple, label: p.mist,
    folders: [p.brightPurple, p.orange, "#4CC38A", "#F06292", "#5AA9F0", p.softViolet, "#E3B341", "#3CC6D3"] },
};

export function applyTheme(name: "light" | "dark"): void {
  const root = document.documentElement;
  for (const [key, value] of Object.entries(themes[name])) root.style.setProperty(`--c-${key}`, value);
  root.style.colorScheme = name;
  root.dataset.theme = name;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", themes[name].bg);
}
