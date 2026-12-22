// The page's address: #panel or #panel/<path>. Each part is encoded, so a file named "50% (a#b).md" keeps its name.
export function toHash(panel: string, arg = ""): string {
  return "#" + panel + (arg ? "/" + arg.split("/").map(encodeURIComponent).join("/") : "");
}

export function readHash(hash: string): { panel: string; arg: string } {
  const [panel, ...rest] = hash.replace(/^#/, "").split("/").map((part) => {
    try { return decodeURIComponent(part); } catch { return part; }  // written by hand, with a plain %
  });
  return { panel: panel || "overview", arg: rest.join("/") };
}
