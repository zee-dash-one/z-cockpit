// Keeps keyboard focus on "the same element" across a re-render (found again by its position in the tree).
function pathOf(root, el) {
  const path = [];
  for (let n = el; n && n !== root; n = n.parentElement) {
    if (!n.parentElement) return null;
    path.unshift([...n.parentElement.children].indexOf(n));
  }
  return path;
}

export function captureFocus(root) {
  const a = document.activeElement;
  if (!a || a === document.body || !root.contains(a)) return null;
  return { path: pathOf(root, a), tag: a.tagName, id: a.id || "" };
}

export function restoreFocus(root, saved) {
  if (!saved || !saved.path) return;
  let el = saved.id ? root.querySelector(`#${CSS.escape(saved.id)}`) : null;
  if (!el) {
    el = root;
    for (const i of saved.path) { el = el && el.children[i]; if (!el) return; }
  }
  if (el && el.tagName === saved.tag && typeof el.focus === "function") el.focus({ preventScroll: true });
}
