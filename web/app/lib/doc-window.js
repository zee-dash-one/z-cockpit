// The full-screen "document window" used to edit things, same look as the Conhecimento reader: a fixed bar (title,
// up to three buttons), tabs, breadcrumbs and the only part that scrolls. Reusable: task editor, generic forms.
// API text enters only through h(). Closing with unsaved changes asks first; Esc follows the same rule.
import { h } from "./dom.js";
import { nextId } from "./ui.js";

/**
 * docWindow({ title, titleInput, crumbs, badge, tabs, ask, primary, closeLabel, isDirty, confirmClose, onClose })
 *  title: text, or { value, onInput, label } for an editable title; crumbs: [{ label, href? }];
 *  tabs: [{ id, label, panel: Node }] (panels stay mounted, only the active one shows); body: Node when there are no tabs;
 *  ask: { label, onclick, disabled?, title? } -> secondary button; primary: { label, onclick, disabled? } -> main button.
 * Returns { dlg, setPrimary({label, disabled}), selectTab(id), close(force) , body }.
 */
export function docWindow({ title, crumbs = [], badge = null, tabs = [], body = null, above = null, ask = null, primary = null, closeLabel = "Fechar", isDirty = () => false, confirmClose = null, onClose = () => {}, danger = false } = {}) {
  const tid = nextId("docwin-t");
  const titleNode = title && typeof title === "object"
    ? (() => { const i = h("input", { id: tid, class: "app-docwin__title-input", type: "text", value: title.value || "", "aria-label": title.label || "Título", maxlength: title.maxlength || 200, autocomplete: "off", spellcheck: "false" }); i.addEventListener("input", () => title.onInput && title.onInput(i.value)); return i; })()
    : h("h2", { id: tid, class: "app-kn-doc-title app-break" }, title || "");
  const askBtn = ask ? h("button", { type: "button", class: "z-btn z-btn--sm", disabled: !!ask.disabled, title: ask.title, onclick: ask.onclick }, ask.label) : null;
  const primaryBtn = primary ? h("button", { type: "button", class: `z-btn z-btn--sm ${danger ? "z-btn--danger" : "z-btn--primary"}`, disabled: !!primary.disabled, onclick: () => primary.onclick() }, primary.label) : null;
  const closeBtn = h("button", { type: "button", class: "z-btn z-btn--sm", onclick: () => requestClose() }, closeLabel);

  const panels = new Map();
  const tabButtons = new Map();
  let current = tabs[0] && tabs[0].id;
  const tabBar = tabs.length > 1 ? h("div", { class: "app-kn-sections", role: "tablist" }) : null;
  for (const t of tabs) {
    panels.set(t.id, h("div", { class: "app-docwin__panel", role: "tabpanel", hidden: t.id !== current }, t.panel));
    if (tabBar) {
      const b = h("button", { type: "button", role: "tab", class: "app-docwin__tab", "aria-selected": String(t.id === current), onclick: () => selectTab(t.id) }, t.label);
      tabButtons.set(t.id, b);
      tabBar.appendChild(b);
    }
  }
  function selectTab(id) {
    if (!panels.has(id)) return;
    current = id;
    for (const [k, p] of panels) p.hidden = k !== id;
    for (const [k, b] of tabButtons) b.setAttribute("aria-selected", String(k === id));
  }

  const crumbNode = crumbs.length ? h("nav", { class: "app-kn-crumbs app-docwin__crumbs", "aria-label": "Onde estou" },
    crumbs.flatMap((c, i) => [i ? h("span", { "aria-hidden": "true" }, " › ") : null, c.href ? h("a", { href: c.href, onclick: () => close(false) }, c.label) : h("span", { "aria-current": i === crumbs.length - 1 ? "page" : undefined }, c.label)])) : null;

  const scroll = h("div", { class: "app-kn-scroll app-docwin__scroll" }, crumbNode, above, tabs.length ? [...panels.values()] : body);
  const dlg = h("dialog", { class: `z-dialog app-docwin${danger ? " z-dialog--danger" : ""}`, "aria-labelledby": tid },
    h("header", { class: "app-kn-bar" }, titleNode, badge, h("span", { class: "app-grow" }), askBtn, primaryBtn, closeBtn),
    tabBar, scroll);

  let closing = false;
  async function requestClose() {
    if (closing) return;
    if (isDirty() && confirmClose) {
      closing = true;
      const ok = await confirmClose();
      closing = false;
      if (!ok) return;
    }
    close(false);
  }
  function close() { if (dlg.open) dlg.close(); else dlg.remove(); }
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); requestClose(); }); // Esc
  dlg.addEventListener("close", () => { dlg.remove(); onClose(); });
  document.body.appendChild(dlg);
  if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");

  return { dlg, body: scroll, selectTab, close,
    setPrimary({ label, disabled } = {}) { if (!primaryBtn) return; if (label !== undefined) primaryBtn.textContent = label; if (disabled !== undefined) primaryBtn.disabled = !!disabled; },
    requestClose };
}
