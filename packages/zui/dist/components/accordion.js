// accordion: <div class="z-accordion" data-z="accordion"> of <details class="z-panel z-accordion__item"> with a
// <summary class="z-accordion__head"> and a <div class="z-accordion__body">. The browser already opens and closes each item
// (Enter, Space, click), so without this module the accordion is complete. The module adds:
//   ArrowDown/Up  next/previous summary with wrap-around
//   Home/End      first/last summary
//   data-z-exclusive on the container: opening an item closes the others
// It owns no state and sets no attributes except closing the other items in exclusive mode, so destroy() only removes the
// listeners. Only the direct items of the container count, so an accordion inside an item is independent.
// "toggle" does not bubble, so it is listened to in the capture phase.
const bound = new WeakMap(); // accordion -> teardown function

const itemsOf = (box) => Array.from(box.children).filter((c) => c.matches && c.matches('details'));
const headOf = (item) => Array.from(item.children).find((c) => c.matches && c.matches('summary')) || null;

export function init(box) {
  if (bound.has(box)) return;

  const onToggle = (e) => {
    const item = e.target;
    if (!box.hasAttribute('data-z-exclusive') || item.parentNode !== box || !item.hasAttribute('open')) return;
    for (const other of itemsOf(box)) if (other !== item && other.hasAttribute('open')) other.removeAttribute('open');
  };
  const onKey = (e) => {
    const head = e.target.closest('summary');
    if (!head || head.parentNode.parentNode !== box) return;
    const heads = itemsOf(box).map(headOf).filter(Boolean);
    const i = heads.indexOf(head);
    let to = null;
    if (e.key === 'ArrowDown') to = heads[(i + 1) % heads.length];
    else if (e.key === 'ArrowUp') to = heads[(i - 1 + heads.length) % heads.length];
    else if (e.key === 'Home') to = heads[0];
    else if (e.key === 'End') to = heads[heads.length - 1];
    if (!to) return;
    e.preventDefault();
    to.focus();
  };
  box.addEventListener('toggle', onToggle, true);
  box.addEventListener('keydown', onKey);
  bound.set(box, () => {
    box.removeEventListener('toggle', onToggle, true);
    box.removeEventListener('keydown', onKey);
  });
}

export function destroy(box) {
  const off = bound.get(box);
  if (!off) return;
  off();
  bound.delete(box);
}
