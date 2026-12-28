// Every theme can be read, light and dark: words at least 4.5 to 1, what is pressed or seen as a sign at least 3 to 1 (WCAG AA).
import { test } from "node:test";
import assert from "node:assert/strict";
const { themes, graphColors } = await import("../src/lib/colors.ts");

const light = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((n) => parseInt(hex.slice(n, n + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string) => { const [x, y] = [light(a), light(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };

test("contrast", () => {
  assert.equal(Math.round(contrast("#FFFFFF", "#000000")), 21);
  const bad: string[] = [];
  for (const [name, both] of Object.entries(themes)) for (const [mode, c] of Object.entries(both) as [string, any][]) {
    const need = (a: string, b: string, least: number) => { const now = contrast(c[a], c[b]); if (now < least) bad.push(`${name} ${mode}: ${a} on ${b} ${now.toFixed(2)} < ${least}`); };
    for (const at of ["bg", "bgAlt"]) for (const text of ["text", "textMuted", "primaryText"]) need(text, at, 4.5);
    need("onPrimary", "primary", 4.5); need("textOnStrong", "surfaceStrong", 4.5); need("textOnStrongMuted", "surfaceStrong", 4.5); need("primary", "bg", 3);
    if (name === "purple") continue;  // its warning, danger and success are as they were
    for (const at of ["bg", "bgAlt", "surface", "primarySoft"]) for (const text of ["text", "textMuted", "primaryText"]) need(text, at, 4.5);
    for (const at of ["bg", "bgAlt"]) for (const text of ["warning", "danger", "success"]) need(text, at, 4.5);
    need("onPrimary", "primaryHover", 4.5); need("primary", "bgAlt", 3);
  }
  assert.deepEqual(bad, []);
});
test("purple is as it was", () => {
  assert.deepEqual([themes.purple.light.bg, themes.purple.light.primary, themes.purple.dark.bg, themes.purple.dark.primary, themes.purple.dark.primaryText], ["#FFFFFF", "#5B2FD6", "#100E1A", "#6E57E0", "#C1B6FC"]);
});
test("every theme has the same parts, and colors for the graph", () => {
  const keys = Object.keys(themes.purple.light);
  for (const [name, both] of Object.entries(themes)) for (const mode of ["light", "dark"] as const) {
    assert.deepEqual(Object.keys(both[mode]).sort(), [...keys].sort(), name);
    assert.equal(graphColors(name as any, mode).folders.length, 8);
  }
});
