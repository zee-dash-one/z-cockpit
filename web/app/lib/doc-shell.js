// The layout of the document editor (zui component z-docedit), as plain DOM: a bar with the title and up to three buttons,
// the breadcrumbs, the tabs, and a body with the big text on the left and the help + choice fields on the right.
// Used inside a <dialog> (doc-window.js: tasks, generic forms) and inline inside the Conhecimento window (kn-edit-ui.js),
// so every text editing screen looks and behaves the same. API text enters only through h().
import { h } from "./dom.js";
import { nextId } from "./ui.js";

/**
 * docShell({ host, title, crumbs, badge, ask, primary, closeLabel, onCloseClick, tabs, onTab, notice, toolbar, body, footer, aside, danger })
 *  host: the element that becomes the .z-docedit (a <dialog>, or a div by default).
 *  title: text, or { value, onInput, label } for an editable title; crumbs: [{ label, href? }];
 *  ask / primary: { label, onclick, disabled?, title? } -> secondary and main button; the close button always exists.
 *  Any of the three may bring its own node instead ({ node }), for screens that already own and drive those buttons; closeNode likewise.
 *  tabs: [{ id, label, panel }] (panels stay mounted, one shows); body: Node used when there are no tabs;
 *  notice / toolbar / footer: nodes above the panels, between, and below; aside: Node for the right column (none -> single column).
 * -> { host, main, titleNode, titleId, setPrimary({label, disabled}), setAsk({label, disabled}), selectTab(id), current() }.
 */
export function docShell({ host = null, closeNode = null, title, crumbs = [], badge = null, ask = null, primary = null, closeLabel = "Fechar", onCloseClick = () => {}, tabs = [], onTab = () => {}, notice = null, toolbar = null, body = null, footer = null, aside = null, danger = false } = {}) {
  const root = host || h("div", { class: "z-docedit" }); // a given host already carries the class
  const tid = nextId("docedit-t");
  const titleNode = title && typeof title === "object"
    ? (() => { const i = h("input", { id: tid, class: "z-docedit__title-input", type: "text", value: title.value || "", "aria-label": title.label || "Título", maxlength: title.maxlength || 200, autocomplete: "off", spellcheck: "false" }); i.addEventListener("input", () => title.onInput && title.onInput(i.value)); return i; })()
    : h("h2", { id: tid, class: "z-docedit__title" }, title || "");
  const askBtn = ask && ask.node ? ask.node : ask ? h("button", { type: "button", class: "z-btn z-btn--sm", disabled: !!ask.disabled, title: ask.title, onclick: () => ask.onclick() }, ask.label) : null;
  const primaryBtn = primary && primary.node ? primary.node : primary ? h("button", { type: "button", class: `z-btn z-btn--sm ${danger ? "z-btn--danger" : "z-btn--primary"}`, disabled: !!primary.disabled, onclick: () => primary.onclick() }, primary.label) : null;
  const closeBtn = closeNode || h("button", { type: "button", class: "z-btn z-btn--sm", onclick: () => onCloseClick() }, closeLabel);

  const panels = new Map();
  const tabButtons = new Map();
  let current = tabs[0] && tabs[0].id;
  const tabBar = tabs.length > 1 ? h("div", { class: "z-docedit__tabs", role: "tablist" }) : null;
  for (const t of tabs) {
    const pid = nextId("docedit-p");
    panels.set(t.id, h("div", { class: "z-docedit__panel", id: pid, role: "tabpanel", hidden: t.id !== current }, t.panel));
    if (tabBar) {
      const b = h("button", { type: "button", role: "tab", class: "z-docedit__tab", "aria-controls": pid, "aria-selected": String(t.id === current), tabindex: t.id === current ? "0" : "-1", onclick: () => selectTab(t.id) });
      b.textContent = t.label;
      tabButtons.set(t.id, b);
      tabBar.appendChild(b);
    }
  }
  function selectTab(id) {
    if (!panels.has(id) || id === current) return;
    current = id;
    for (const [k, p] of panels) p.hidden = k !== id;
    for (const [k, b] of tabButtons) { b.setAttribute("aria-selected", String(k === id)); b.setAttribute("tabindex", k === id ? "0" : "-1"); }
    onTab(id);
  }
  if (tabBar) tabBar.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    const ids = [...tabButtons.keys()];
    const next = ids[(ids.indexOf(current) + (e.key === "ArrowRight" ? 1 : ids.length - 1)) % ids.length];
    e.preventDefault();
    selectTab(next);
    tabButtons.get(next).focus();
  });

  const crumbNode = crumbs.length ? h("nav", { class: "z-docedit__crumbs", "aria-label": "Onde estou" },
    crumbs.flatMap((c, i) => [i ? h("span", { "aria-hidden": "true" }, " › ") : null, c.href ? h("a", { href: c.href, onclick: () => onCloseClick(c) }, c.label) : h("span", { "aria-current": i === crumbs.length - 1 ? "page" : undefined }, c.label)])) : null;

  const main = h("div", { class: "z-docedit__main" }, notice, toolbar, tabs.length ? [...panels.values()] : body, footer);
  root.replaceChildren(...[
    h("header", { class: "z-docedit__bar" }, titleNode, badge, h("span", { class: "z-docedit__spacer" }), h("div", { class: "z-docedit__actions" }, askBtn, primaryBtn, closeBtn)),
    crumbNode,
    tabBar,
    h("div", { class: `z-docedit__body${aside ? "" : " z-docedit__body--solo"}` }, main, aside ? h("aside", { class: "z-docedit__aside", "aria-label": "Ajuda e campos" }, aside) : null),
  ].filter(Boolean));
  return {
    host: root, main, titleNode, titleId: tid,
    setPrimary({ label, disabled } = {}) { if (!primaryBtn) return; if (label !== undefined) primaryBtn.textContent = label; if (disabled !== undefined) primaryBtn.disabled = !!disabled; },
    setAsk({ label, disabled } = {}) { if (!askBtn) return; if (label !== undefined) askBtn.textContent = label; if (disabled !== undefined) askBtn.disabled = !!disabled; },
    selectTab, current: () => current,
  };
}
