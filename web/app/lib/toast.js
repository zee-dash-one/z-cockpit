/* Dismissible bottom-right toast notifications. */
import { h } from "./dom.js";
import { alertBox } from "./ui.js";

/**
 * Append a dismissible toast into `container` and auto-remove after `timeoutMs`.
 * Returns `{ node, dismiss }` so callers and tests can dismiss programmatically.
 */
export function showToast(container, tone, title, text, opts = {}) {
  const schedule = opts.schedule || setTimeout;
  const cancel = opts.cancel || clearTimeout;
  const timeoutMs = opts.timeoutMs ?? (tone === "fail" ? 15_000 : 7_000);

  let timer = null;
  let closed = false;

  const holder = h("div", { class: "app-toast" });
  const dismiss = () => {
    if (closed) return;
    closed = true;
    if (timer !== null) { cancel(timer); timer = null; }
    if (holder.parentNode) holder.parentNode.removeChild(holder);
  };

  const box = alertBox(tone, title, text);
  box.appendChild(h("button", {
    type: "button",
    class: "z-btn z-btn--sm app-toast-close",
    "aria-label": "Dispensar aviso",
    title: "Dispensar aviso",
    onclick: dismiss,
  }, "×"));
  holder.appendChild(box);
  container.appendChild(holder);

  if (timeoutMs > 0) timer = schedule(dismiss, timeoutMs);
  return { node: holder, dismiss };
}
