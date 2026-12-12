// range: <input type="range" class="z-range" data-z="range">
// Keeps --z-fill (the fraction of the track up to the thumb, 0..1) and sets the tick marks: --z-ticks (the number of
// intervals, at most 12) plus data-ticks, which turns the marks on in CSS. If aria-describedby names an <output>, its
// value follows the range. Without JS the track shows with no fill and no marks.
const MAX_TICKS = 12;
const bound = new WeakMap(); // input -> teardown function

const num = (v, fallback) => {
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : fallback;
};

function outputOf(r) {
  const scope = r.getRootNode ? r.getRootNode() : r.top?.();
  for (const id of String(r.getAttribute('aria-describedby') ?? '').split(/\s+/).filter(Boolean)) {
    const node = scope?.getElementById?.(id) ?? scope?.querySelector?.(`#${id}`);
    if (node && String(node.tagName).toLowerCase() === 'output') return node;
  }
  return null;
}

export function init(r) {
  if (bound.has(r)) return;
  const min = num(r.getAttribute('min'), 0);
  const max = num(r.getAttribute('max'), 100);
  const step = num(r.getAttribute('step'), 1) > 0 ? num(r.getAttribute('step'), 1) : 1;
  const out = outputOf(r);
  const saved = { ticks: r.getAttribute('data-ticks') };

  const sync = () => {
    const span = max - min;
    const f = span > 0 ? Math.min(1, Math.max(0, (num(r.value, min) - min) / span)) : 0;
    r.style.setProperty('--z-fill', String(f));
    if (out) out.value = r.value;
  };
  r.style.setProperty('--z-ticks', String(Math.max(1, Math.min(Math.round((max - min) / step), MAX_TICKS))));
  r.setAttribute('data-ticks', '');
  r.addEventListener('input', sync);
  sync();

  bound.set(r, () => {
    r.removeEventListener('input', sync);
    r.style.removeProperty('--z-fill');
    r.style.removeProperty('--z-ticks');
    if (saved.ticks === null) r.removeAttribute('data-ticks');
    else r.setAttribute('data-ticks', saved.ticks);
  });
}

export function destroy(r) {
  bound.get(r)?.();
  bound.delete(r);
}
