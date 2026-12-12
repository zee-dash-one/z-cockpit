// zui runtime: binds behavior to elements by data-z="name [name…]". Progressive enhancement:
// markup works without it. Import once: <script type="module" src="zui.js"></script>
// A name with no registered module is loaded on demand through the loader (setLoader).
const modules = new Map();     // name -> { init, destroy }
const bound = new WeakMap();   // element -> Set of bound names
const loading = new Map();     // name -> { promise, roots: Set } while the module is on its way
const VALID_NAME = /^[a-z][a-z0-9-]*$/;
let loader = null;

export function register(name, mod) {
  modules.set(name, mod);
}

/** Sets how unknown names are turned into modules: fn(name) -> Promise<{ init, destroy? }>. */
export function setLoader(fn) {
  loader = fn;
}

/** Resolves when no module load is pending (including loads started by modules that just arrived). */
export async function ready() {
  while (loading.size) await Promise.allSettled([...loading.values()].map((l) => l.promise));
}

function targets(root) {
  const own = root.matches?.('[data-z]') ? [root] : [];
  return [...own, ...root.querySelectorAll('[data-z]')];
}

function names(el) {
  return String(el.dataset.z || '').split(/\s+/).filter(Boolean);
}

function load(name, root) {
  const pending = loading.get(name);
  if (pending) {
    pending.roots.add(root);
    return;
  }
  const entry = { roots: new Set([root]) };
  entry.promise = (async () => {
    try {
      register(name, await loader(name));
    } catch (err) {
      console.warn(`zui: could not load "${name}"`, err);
      return;
    } finally {
      loading.delete(name);
    }
    for (const r of entry.roots) init(r);
  })();
  loading.set(name, entry);
}

/** Binds every registered, not yet bound [data-z] element in root (root included). Returns how many bindings were made. */
export function init(root = document) {
  let count = 0;
  for (const el of targets(root)) {
    let done = bound.get(el);
    for (const name of names(el)) {
      const mod = modules.get(name);
      if (!mod) {
        if (loader && VALID_NAME.test(name)) load(name, root);
        continue;
      }
      if (done?.has(name)) continue;
      try {
        mod.init(el);
      } catch (err) {
        console.error(`zui: init of "${name}" failed`, el, err); // one bad element must not stop the others from binding
        continue;
      }
      if (!done) bound.set(el, (done = new Set()));
      done.add(name);
      count++;
    }
  }
  return count;
}

/** Unbinds every bound [data-z] element under root. */
export function destroy(root = document) {
  for (const el of targets(root)) {
    const done = bound.get(el);
    if (!done) continue;
    for (const name of done) modules.get(name)?.destroy?.(el);
    bound.delete(el);
  }
}

if (typeof document !== 'undefined') {
  setLoader((name) => import(new URL(`./components/${name}.js`, import.meta.url)));
  const start = () => init();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, { once: true });
  else start();
}
