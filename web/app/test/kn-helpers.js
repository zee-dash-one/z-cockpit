// Tiny walkers for the fake DOM (it has no querySelector).
export const all = (node, pred, out = []) => {
  if (!node || node.nodeType !== 1) return out;
  if (pred(node)) out.push(node);
  for (const c of node.childNodes) all(c, pred, out);
  return out;
};
export const byTag = (node, tag) => all(node, (n) => n.tagName === tag.toUpperCase());
export const byClass = (node, cls) => all(node, (n) => (n.getAttribute("class") || "").split(/\s+/).includes(cls));
export const links = (node) => byTag(node, "a");
export const hrefs = (node) => links(node).map((a) => a.getAttribute("href"));
