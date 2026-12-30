// The enlarged picture (components/Picture.svelte): one for the whole page; and a video or sound that does not play.
import { t } from "./i18n";
export const picture = $state({ src: "", alt: "" });

export function enlarge(src: string, alt = ""): void { picture.src = src; picture.alt = alt; }

/** A click anywhere: on a picture of a note, or one marked data-large, that is no link. True: it opens. */
export function clicked(e: MouseEvent): boolean {
  const img = e.target as HTMLElement;
  if (!(img instanceof HTMLImageElement) || !img.naturalWidth || !img.closest(".md, [data-large]") || img.closest(".md a, .cm-editor")) return false;
  e.preventDefault();
  enlarge(img.currentSrc || img.src, img.alt);
  return true;
}

/** A video or sound of a note this browser cannot play (its kind, or the file is gone): the file itself, to open or save. */
export function unplayed(e: Event): void {
  const player = e.target as HTMLElement;
  if (!(player instanceof HTMLMediaElement) || player.hidden || !player.closest(".md p, .md li, .md td")) return;
  const a = document.createElement("a"), src = new URL(player.currentSrc || player.src, location.href);
  Object.assign(a, { className: "unplayed", href: src.href, target: "_blank", rel: "noopener", textContent: t("media.cannot", { name: player.title || src.searchParams.get("name") || "" }) });
  player.hidden = true;
  player.after(a);
}
