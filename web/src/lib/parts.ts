// What goes on and off (runtime/core/parts.py): the Settings screen and the screen of a part that is off show the same.
import { api } from "./api";
import { lang } from "./i18n";
import { toHtml } from "./plain";

export type Part = { name: string; on: boolean | null; default: boolean; whole: boolean; can: boolean; how: string; howOff: string; texts: Record<string, [string, string]> };
export const titleOf = (p: Part): string => toHtml((p.texts[lang()] ?? p.texts.en)[0]);
export const aboutOf = (p: Part): string => toHtml((p.texts[lang()] ?? p.texts.en)[1]);

/** Switches a part of the whole brain; the page begins anew with it. */
export async function switchPart(p: Part, on: boolean): Promise<void> {
  await api.act("settings", "part", { name: p.name, on });
  location.reload();
}
