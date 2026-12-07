// Moving between documents and sections without blanking the screen: the old content fades out, a loader sits in the
// middle and the new content fades in. The window (title bar and section menu) stays. Timing follows the ZUI tokens.
import { h } from "./dom.js";
import { loading } from "./ui.js";

export const FADE_MS = 200; // half of --z-dur-fast (400 ms), the same value the CSS uses

const classes = (n) => String((n && n.getAttribute && n.getAttribute("class")) || "").split(" ");
function find(node, name) {
  if (classes(node).includes(name)) return node;
  for (const c of Array.from((node && node.childNodes) || [])) {
    const hit = find(c, name);
    if (hit) return hit;
  }
  return null;
}
const isDoc = (r) => !!(r.slug || (r.params && r.params.caminho));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Called by the app before it loads `next`. null = let the app do its normal full-page loading.
 * Otherwise the app keeps `node` on screen, waits for `ready` and then calls `enter(newNode)`.
 */
export function leaveForNavigation(prev, next, node, { wait = sleep } = {}) {
  if (!prev || !node || prev.name !== "conhecimento" || next.name !== "conhecimento" || prev.section || next.section) return null;
  const from = isDoc(prev);
  const to = isDoc(next);
  if (!from && !to) return null;
  const win = find(node, "app-kn-window");
  const reading = win && find(win, "app-kn-scroll");
  const target = to ? reading : win; // inside a document only the text changes; closing fades the whole window
  if (target) target.setAttribute("data-fade", "out");
  const host = win || node;
  if (to && !find(host, "app-kn-loader")) host.appendChild(h("div", { class: win ? "app-kn-loader" : "app-kn-loader app-kn-loader--screen" }, loading()));
  return {
    ready: wait(FADE_MS),
    enter(fresh) {
      if (!to) return;
      const shown = from ? find(fresh, "app-kn-scroll") : find(fresh, "app-kn-window");
      if (shown) shown.setAttribute("data-fade", "in");
    },
  };
}
