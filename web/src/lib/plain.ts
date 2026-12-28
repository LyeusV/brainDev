/** A short text with `code` in it as HTML; everything else stays text. */
export const toHtml = (text: string): string =>
  text.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!).replace(/`([^`]+)`/g, "<code>$1</code>");
