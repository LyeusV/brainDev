// Every color of the web view lives here. Change a value and the whole app follows.
// Six themes, each light and dark (test/colors.test.mts measures the contrast of the new ones). Purple, the default: the user's colors
// (2026-12-16) and lyeusv.com shades. Nord, Everforest, Rosé Pine and Gruvbox (all MIT) keep their own background, text and accent; where an
// accent is too pale to read or to press, a darker shade of it stands in.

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
  warning: string; danger: string; success: string; shadow: string;
};

const p = palette;

export type Mode = "light" | "dark";
const purple: Record<Mode, Tokens> = {
  light: {
    bg: p.white, bgAlt: p.paper, surface: p.lightLilac, surfaceStrong: p.darkPlum, border: p.lavender, divider: p.silver,
    text: p.darkPlum, textMuted: p.greyPurple, textOnStrong: p.white, textOnStrongMuted: p.paleLilac,
    primary: p.deepPurple, primaryText: p.deepPurple, primaryHover: p.purpleHover, primarySoft: p.lilac50, onPrimary: p.white, accent: p.brightPurple,
    warning: p.orange, danger: p.red, success: "#3A9D5D", shadow: "rgba(25, 21, 33, 0.08)",
  },
  dark: {
    bg: p.night0, bgAlt: p.night1, surface: p.night2, surfaceStrong: p.night4, border: p.night3, divider: p.night3,
    text: p.mist, textMuted: p.ash, textOnStrong: p.mist, textOnStrongMuted: p.paleLilac,
    primary: p.siteViolet, primaryText: p.softViolet, primaryHover: p.brightPurple, primarySoft: p.night3, onPrimary: p.white, accent: p.softViolet,
    warning: p.orange, danger: p.red, success: "#3A9D5D", shadow: "rgba(0, 0, 0, 0.35)",
  },
};

const plain: Record<Mode, Tokens> = {
  light: {
    bg: "#FFFFFF", bgAlt: "#F7F7F8", surface: "#F0F0F2", surfaceStrong: "#1F2023", border: "#D4D4D8", divider: "#E4E4E7",
    text: "#1F2023", textMuted: "#5B5D66", textOnStrong: "#FFFFFF", textOnStrongMuted: "#C4C5CB",
    primary: "#2563EB", primaryText: "#1D4ED8", primaryHover: "#1D4ED8", primarySoft: "#E8EFFD", onPrimary: "#FFFFFF", accent: "#3B82F6",
    warning: "#8A5300", danger: "#C0282D", success: "#1E7A3E", shadow: "rgba(30, 30, 30, 0.08)",
  },
  dark: {
    bg: "#141416", bgAlt: "#1C1C1F", surface: "#242428", surfaceStrong: "#0C0C0E", border: "#34343A", divider: "#2B2B30",
    text: "#ECECEE", textMuted: "#A6A7AE", textOnStrong: "#ECECEE", textOnStrongMuted: "#B4B5BC",
    primary: "#2F6FEB", primaryText: "#8AB4F8", primaryHover: "#2762D6", primarySoft: "#22304D", onPrimary: "#FFFFFF", accent: "#8AB4F8",
    warning: "#E8B45A", danger: "#F28B82", success: "#7BC893", shadow: "rgba(0, 0, 0, 0.35)",
  },
};
const nord: Record<Mode, Tokens> = {
  light: {
    bg: "#ECEFF4", bgAlt: "#F5F7FA", surface: "#E1E6EE", surfaceStrong: "#2E3440", border: "#C5CEDB", divider: "#D8DEE9",
    text: "#2E3440", textMuted: "#4C566A", textOnStrong: "#ECEFF4", textOnStrongMuted: "#C2C9D6",
    primary: "#4A688F", primaryText: "#3B5A84", primaryHover: "#3E5A7E", primarySoft: "#DAE2EE", onPrimary: "#FFFFFF", accent: "#5E81AC",
    warning: "#7F5200", danger: "#A92F3B", success: "#3F6B31", shadow: "rgba(30, 30, 30, 0.08)",
  },
  dark: {
    bg: "#2E3440", bgAlt: "#353C4A", surface: "#3B4252", surfaceStrong: "#242933", border: "#4C566A", divider: "#434C5E",
    text: "#ECEFF4", textMuted: "#C2C9D6", textOnStrong: "#ECEFF4", textOnStrongMuted: "#C2C9D6",
    primary: "#88C0D0", primaryText: "#9AD0DF", primaryHover: "#9CCEDB", primarySoft: "#3F4E5E", onPrimary: "#2E3440", accent: "#88C0D0",
    warning: "#EBCB8B", danger: "#F3A9B0", success: "#A9C594", shadow: "rgba(0, 0, 0, 0.35)",
  },
};
const everforest: Record<Mode, Tokens> = {
  light: {
    bg: "#FDF6E3", bgAlt: "#F8F1DC", surface: "#F2ECD3", surfaceStrong: "#3A464C", border: "#D9D3B8", divider: "#E6E0C8",
    text: "#4A565D", textMuted: "#5A676E", textOnStrong: "#FDF6E3", textOnStrongMuted: "#D3C6AA",
    primary: "#5F6F00", primaryText: "#566400", primaryHover: "#525F00", primarySoft: "#EDEFCB", onPrimary: "#FFFFFF", accent: "#8DA101",
    warning: "#805300", danger: "#B32F2D", success: "#46701E", shadow: "rgba(30, 30, 30, 0.08)",
  },
  dark: {
    bg: "#2D353B", bgAlt: "#343F44", surface: "#3D484D", surfaceStrong: "#232A2E", border: "#4F585E", divider: "#475258",
    text: "#D3C6AA", textMuted: "#BDB59F", textOnStrong: "#D3C6AA", textOnStrongMuted: "#BDB59F",
    primary: "#A7C080", primaryText: "#B8CF94", primaryHover: "#B7CE93", primarySoft: "#3C4740", onPrimary: "#2D353B", accent: "#A7C080",
    warning: "#DBBC7F", danger: "#F2A09B", success: "#A7C080", shadow: "rgba(0, 0, 0, 0.35)",
  },
};
const rosePine: Record<Mode, Tokens> = {
  light: {
    bg: "#FAF4ED", bgAlt: "#FFFAF3", surface: "#F2E9E1", surfaceStrong: "#464261", border: "#DFDAD9", divider: "#E9E1DB",
    text: "#464261", textMuted: "#625E7A", textOnStrong: "#FAF4ED", textOnStrongMuted: "#CECACD",
    primary: "#A04B63", primaryText: "#93415A", primaryHover: "#8C3D54", primarySoft: "#F5E4E2", onPrimary: "#FFFFFF", accent: "#B4637A",
    warning: "#835200", danger: "#B02A3C", success: "#356E4B", shadow: "rgba(30, 30, 30, 0.08)",
  },
  dark: {
    bg: "#191724", bgAlt: "#1F1D2E", surface: "#26233A", surfaceStrong: "#12101B", border: "#403D52", divider: "#2F2C42",
    text: "#E0DEF4", textMuted: "#A8A4C0", textOnStrong: "#E0DEF4", textOnStrongMuted: "#A8A4C0",
    primary: "#EBBCBA", primaryText: "#EBBCBA", primaryHover: "#F2CFCD", primarySoft: "#3A2E3D", onPrimary: "#191724", accent: "#EBBCBA",
    warning: "#F6C177", danger: "#F08AA5", success: "#8FCFA8", shadow: "rgba(0, 0, 0, 0.35)",
  },
};
const gruvbox: Record<Mode, Tokens> = {
  light: {
    bg: "#FBF1C7", bgAlt: "#F9F5D7", surface: "#F2E5BC", surfaceStrong: "#3C3836", border: "#D5C4A1", divider: "#E6D8AE",
    text: "#3C3836", textMuted: "#665C54", textOnStrong: "#FBF1C7", textOnStrongMuted: "#D5C4A1",
    primary: "#AF3A03", primaryText: "#A03503", primaryHover: "#963202", primarySoft: "#F5E0B0", onPrimary: "#FFFFFF", accent: "#D65D0E",
    warning: "#7F4F00", danger: "#9D0006", success: "#5A600F", shadow: "rgba(30, 30, 30, 0.08)",
  },
  dark: {
    bg: "#282828", bgAlt: "#32302F", surface: "#3C3836", surfaceStrong: "#1D2021", border: "#504945", divider: "#45403D",
    text: "#EBDBB2", textMuted: "#C5B69C", textOnStrong: "#EBDBB2", textOnStrongMuted: "#BDAE93",
    primary: "#FE8019", primaryText: "#FE9F50", primaryHover: "#FF9A45", primarySoft: "#4A3526", onPrimary: "#282828", accent: "#FE8019",
    warning: "#FABD2F", danger: "#FC8C7E", success: "#B8BB26", shadow: "rgba(0, 0, 0, 0.35)",
  },
};

/** In the order they are offered. */
export const themes = { purple, plain, nord, everforest, rosePine, gruvbox };
export type Theme = keyof typeof themes;
export const isTheme = (name: unknown): name is Theme => typeof name === "string" && Object.hasOwn(themes, name);

// Graph panel (canvas, so not CSS variables). Folders take folderColors in turn (sorted by name).
type Graph = { node: string; ghost: string; link: string; linkActive: string;
  label: string; folders: string[] };
const purpleGraph: Record<Mode, Graph> = {
  light: { node: p.greyPurple, ghost: p.silver, link: p.lavender, linkActive: p.deepPurple, label: p.darkPlum,
    folders: [p.deepPurple, p.orange, "#2E9E6B", "#D6457A", "#2F80C9", p.brightPurple, "#B7791F", "#0F9AA8"] },
  dark: { node: p.ash, ghost: p.greyPurple, link: p.greyPurple, linkActive: p.brightPurple, label: p.mist,
    folders: [p.brightPurple, p.orange, "#4CC38A", "#F06292", "#5AA9F0", p.softViolet, "#E3B341", "#3CC6D3"] },
};

const folders: Record<Mode, string[]> = { light: ["#B45309", "#2E8B62", "#C03A6B", "#2B72B3", "#7A5BD0", "#8A6A10", "#0E7F8C"], dark: ["#FFB547", "#4CC38A", "#F06292", "#5AA9F0", "#C1B6FC", "#E3B341", "#3CC6D3"] };
export function graphColors(theme: Theme, mode: Mode): Graph {
  if (theme === "purple") return purpleGraph[mode];
  const c = themes[theme][mode];
  return { node: c.textMuted, ghost: c.border, link: c.border, linkActive: c.primary, label: c.text, folders: [c.primary, ...folders[mode]] };
}

export function applyTheme(theme: Theme, mode: Mode): void {
  const root = document.documentElement, c = themes[theme][mode];
  for (const [key, value] of Object.entries(c)) root.style.setProperty(`--c-${key}`, value);
  root.style.colorScheme = mode;
  root.dataset.theme = mode;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", c.bg);
}
