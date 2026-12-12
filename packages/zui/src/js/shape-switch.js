// Corner shape switch: <div data-z="shape-switch" [data-z-shape-persist]> with buttons
// data-z-shape-value="chamfer|semi|round|square" and aria-pressed. Sets <html data-z-shape>.
const KEY = 'zui-shape';
const handlers = new WeakMap();

function apply(el, value) {
  const html = el.ownerDocument.documentElement;
  if (value === 'chamfer') html.removeAttribute('data-z-shape');
  else html.dataset.zShape = value;
  for (const b of el.querySelectorAll('[data-z-shape-value]')) {
    b.setAttribute('aria-pressed', b.dataset.zShapeValue === value ? 'true' : 'false');
  }
}

function store(op, value) {
  try {
    return op === 'get' ? globalThis.localStorage?.getItem(KEY) : globalThis.localStorage?.setItem(KEY, value);
  } catch {
    return null; // storage blocked (private mode, policy): the switch still works for this page
  }
}

export function init(el) {
  const persist = el.hasAttribute('data-z-shape-persist');
  if (persist) {
    const saved = store('get');
    const known = [...el.querySelectorAll('[data-z-shape-value]')].some((b) => b.dataset.zShapeValue === saved);
    if (known) apply(el, saved);
  }
  const onClick = (e) => {
    const b = e.target.closest('[data-z-shape-value]');
    if (!b) return;
    apply(el, b.dataset.zShapeValue);
    if (persist) store('set', b.dataset.zShapeValue);
  };
  el.addEventListener('click', onClick);
  handlers.set(el, onClick);
}

export function destroy(el) {
  const onClick = handlers.get(el);
  if (onClick) el.removeEventListener('click', onClick);
  handlers.delete(el);
}
