// Builders for zui markup. They only create elements through h(), so API text stays text.
import { h, icon } from "./dom.js";
import { parseTs, pctText } from "./format.js";
import { bindDetailsMenu, installMenuDismiss } from "./menu-dismiss.js";

const ICON_SORT = "M8 5v14M5 16l3 3 3-3M16 19V5M13 8l3-3 3 3";
const ICON_SEARCH = ["M16 16l4 4"];
const ICON_ALERT = {
  ok: ["M8 12.5l3 3 5-6"],
  info: ["M12 11v5M12 8h.01"],
  warn: ["M12 4l9 16H3z", "M12 10v4M12 17h.01"],
  fail: ["M6 6l12 12M18 6L6 18"],
};

let uid = 0;
export const nextId = (prefix = "u") => `${prefix}-${(uid += 1)}`;

/** @deprecated use status-ui.js */

export function panel({ title, meta, id } = {}, ...body) {
  return h("section", { class: "z-panel", id },
    title || meta ? h("div", { class: "z-panel__head" }, h("h2", { class: "z-panel__title" }, title), meta ? h("span", { class: "z-panel__meta" }, meta) : null) : null,
    h("div", { class: "z-panel__body z-stack z-gap-3" }, body));
}

export function alertBox(tone, title, text, { role } = {}) {
  const t = tone === "danger" ? "fail" : tone;
  return h("div", { class: "z-panel z-panel--tone z-alert", "data-tone": t, role: role || (t === "fail" || t === "warn" ? "alert" : "status") },
    h("span", { class: "z-alert__icon" }, icon("M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", ...(ICON_ALERT[t] || ICON_ALERT.info))),
    h("div", { class: "z-alert__body" }, title ? h("strong", { class: "z-alert__title" }, title) : null, text ? h("span", { class: "z-alert__text" }, text) : null));
}

/** Indeterminate progress bar for "carregando". */
export function loading(label = "Carregando") {
  return h("div", { class: "app-loading", role: "status" }, h("progress", { class: "z-progress", "aria-label": label }), h("span", { class: "z-text-caption" }, `${label}...`));
}

export function empty(text) {
  return h("p", { class: "app-empty z-text-caption" }, text);
}

/** Result of a failed block: an alert that keeps the rest of the screen alive. */
export function blockError(title, err, message) {
  return alertBox("fail", title, message || (err && err.message) || "falha ao carregar");
}

/** Segmented meter. state: "ok"|"warn"|"fail"|null (null = no ruler, no colour word). */
export function meter({ label, pct, state = null, text, segments } = {}) {
  const known = typeof pct === "number" && Number.isFinite(pct);
  const value = known ? Math.max(0, Math.min(100, pct)) : 0;
  const word = { ok: "Normal", warn: "Atenção", fail: "Crítico" }[state];
  const shown = text || (known ? pctText(pct) : "sem dado");
  const style = { "--z-value": value };
  if (segments) style["--z-meter-segments"] = segments;
  return h("div", { class: "z-meter", role: "meter", "aria-label": label, "aria-valuemin": 0, "aria-valuemax": 100, "aria-valuenow": known ? Math.round(value) : undefined,
    "aria-valuetext": `${word ? word + ", " : ""}${shown}`, "data-state": known ? state : undefined, style },
    h("div", { class: "z-meter__head" }, h("span", null, label), h("span", { class: "z-meter__state" }, word ? `${word} / ${shown}` : shown)),
    h("div", { class: "z-meter__bar", "aria-hidden": "true" }));
}

export function gauge({ label, pct, text, small = true } = {}) {
  const known = typeof pct === "number" && Number.isFinite(pct);
  const v = known ? Math.max(0, Math.min(100, pct)) : 0;
  const svgNs = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNs, "svg");
  svg.setAttribute("class", "z-gauge__ring");
  svg.setAttribute("viewBox", "0 0 100 100");
  svg.setAttribute("aria-hidden", "true");
  for (const cls of ["z-gauge__track", "z-gauge__fill"]) {
    const c = document.createElementNS(svgNs, "circle");
    c.setAttribute("class", cls);
    c.setAttribute("cx", "50"); c.setAttribute("cy", "50"); c.setAttribute("r", "44");
    if (cls.endsWith("fill")) c.setAttribute("pathLength", "100");
    svg.appendChild(c);
  }
  return h("div", { class: `z-gauge${small ? " z-gauge--sm" : ""}`, role: "progressbar", "aria-label": label, "aria-valuemin": 0, "aria-valuemax": 100,
    "aria-valuenow": known ? Math.round(v) : undefined, "aria-valuetext": text || (known ? pctText(pct) : "sem dado"), style: { "--z-value": v } },
    svg, h("span", { class: "z-gauge__value", "aria-hidden": "true" }, known ? (text || pctText(pct)) : "—"));
}

/** Key/value list: pairs of [label, node|text]. */
export function kv(pairs) {
  return h("dl", { class: "z-list z-list--kv" }, pairs.filter(Boolean).map(([k, v]) => h("div", { class: "z-list__item" }, h("dt", null, k), h("dd", null, v))));
}

export function button(label, { onclick, kind = "", small = true, disabled = false, title, type = "button" } = {}) {
  const cls = ["z-btn", small ? "z-btn--sm" : "", kind ? `z-btn--${kind}` : ""].filter(Boolean).join(" ");
  return h("button", { type, class: cls, onclick, disabled, title }, label);
}

/** Runs `fn` with the button busy (aria-busy + disabled), always releasing it. */
export async function withBusy(btn, fn) {
  btn.setAttribute("aria-busy", "true");
  btn.disabled = true;
  try { return await fn(); } finally { btn.removeAttribute("aria-busy"); btn.disabled = false; }
}

/**
 * zui table panel (sort, search, pagination via data-z="table"). The caller must run zui.init on the result's container.
 * columns: [{ label, num?, sort? (default true), cell(row) -> child, value?(row) -> sort key }]; rows: any[].
 */
export function dataTable({ title, label, columns, rows, pageSize = 10, searchLabel = "Buscar", emptyText = "Nada encontrado.", keep }) {
  // `keep` is the table id: app.js restores search, sort, page size and page across refreshes by it
  const sizeId = nextId("pp");
  const head = columns.map((c) => h("th", { scope: "col", class: c.num ? "z-table__num" : undefined, "aria-sort": c.sort === false ? undefined : "none" },
    c.sort === false ? c.label : h("button", { type: "button", class: "z-table__sort" }, c.label, (() => { const s = icon(ICON_SORT); s.setAttribute("class", "z-table__sort-icon"); return s; })())));
  const body = rows.map((r) => h("tr", null, columns.map((c) => {
    const v = c.value ? c.value(r) : undefined;
    return h("td", { class: c.num ? "z-table__num" : undefined, "data-value": v === undefined || v === null ? undefined : v }, c.cell(r));
  })));
  const search = h("input", { type: "search", "aria-label": searchLabel, placeholder: `${searchLabel}...`, autocomplete: "off" });
  const sel = h("select", { id: sizeId, "data-z": "select", "data-z-size-select": true },
    [10, 25, 50].map((n) => h("option", { value: n, selected: n === pageSize }, n)));
  return h("div", { class: "z-panel", "data-z": "table", "data-z-page-size": pageSize, "data-table-id": keep },
    h("div", { class: "z-table__bar" },
      h("h2", { class: "z-table__title" }, h("span", null, `${title} (`, h("span", { "data-z-found": true }, rows.length), ")")),
      h("div", { class: "z-table__search" }, h("span", { class: "z-input" }, (() => { const s = icon("M11 5a6 6 0 1 0 0 12 6 6 0 0 0 0-12z", ...ICON_SEARCH); s.setAttribute("class", "z-input__icon"); return s; })(), search))),
    h("div", { class: "z-table__scroll", role: "region", "aria-label": label || title, tabindex: "0" },
      h("table", { class: "z-table" }, h("thead", null, h("tr", null, head)),
        h("tbody", null, body, h("tr", { class: "z-table__empty", hidden: rows.length > 0 }, h("td", { colspan: columns.length }, emptyText))))),
    rows.length > pageSize ? h("div", { class: "z-table__foot" },
      h("span", { class: "z-table__pages" }, h("label", { for: sizeId }, "Itens por página:"), h("span", { class: "z-input z-select z-table__size" }, sel),
        h("nav", { class: "z-pagination z-pagination--sm", "aria-label": `Paginação: ${title}` }, h("ul")))) : null);
}

export function link(href, text, attrs) {
  return h("a", { href, ...attrs }, text);
}

/**
 * Confirmation dialog built on <dialog class="z-dialog">; resolves true (confirm) or false (cancel/escape).
 * `needsCheck` adds a checkbox the user must tick; `typed` asks to type that exact text (the item name) before confirming.
 */
export function confirmDialog({ title, body, confirmLabel = "Confirmar", danger = false, needsCheck = null, typed = null }) {
  return new Promise((resolve) => {
    const tid = nextId("dlg-t"), did = nextId("dlg-d"), cid = nextId("dlg-c"), xid = nextId("dlg-x");
    const confirmBtn = h("button", { type: "submit", class: `z-btn ${danger ? "z-btn--danger" : "z-btn--primary"}`, value: "confirm", disabled: !!(needsCheck || typed) }, confirmLabel);
    const gate = () => { confirmBtn.disabled = !!((check && !check.querySelector("input").checked) || (typedInput && typedInput.value !== typed)); };
    const check = needsCheck ? h("label", { class: "z-check", for: cid }, h("input", { id: cid, type: "checkbox", onchange: gate }), h("span", null, needsCheck)) : null;
    const typedInput = typed ? h("input", { id: xid, type: "text", autocomplete: "off", spellcheck: "false", oninput: gate, "aria-describedby": did }) : null;
    const dlg = h("dialog", { class: `z-dialog${danger ? " z-dialog--danger" : ""}`, "aria-labelledby": tid, "aria-describedby": did },
      h("form", { method: "dialog", class: "z-dialog__form" },
        h("h4", { class: "z-dialog__title", id: tid }, title),
        h("div", { class: "z-dialog__body z-stack z-gap-3" }, h("p", { id: did }, body), check,
          typedInput ? h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: xid }, `Digite ${typed} para confirmar`), h("span", { class: "z-input" }, typedInput)) : null),
        h("div", { class: "z-dialog__actions" }, h("button", { type: "submit", class: "z-btn", value: "cancel", formnovalidate: true }, "Cancelar"), confirmBtn)));
    dlg.addEventListener("close", () => { const ok = dlg.returnValue === "confirm"; dlg.remove(); resolve(ok); });
    document.body.appendChild(dlg);
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  });
}

export function fullScreenModal({ title, subtitle = "", body, actions = [], onClose = null } = {}) {
  const tid = nextId("modal");
  const dlg = h("dialog", { class: "z-dialog app-dialog app-dialog--full", "aria-labelledby": tid },
    h("form", { method: "dialog", class: "z-dialog__form" },
      h("div", { class: "app-dialog--full__head" },
        h("div", { class: "z-stack z-gap-1" },
          h("h4", { class: "z-dialog__title", id: tid }, title || ""),
          subtitle ? h("span", { class: "app-sub" }, subtitle) : null),
        h("button", { type: "submit", class: "z-btn", value: "close" }, "Fechar")),
      h("div", { class: "z-dialog__body z-stack z-gap-3" }, body),
      actions.length ? h("div", { class: "z-dialog__actions" }, ...actions) : null));
  dlg.addEventListener("close", () => { dlg.remove(); if (onClose) onClose(); });
  document.body.appendChild(dlg);
  if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  return dlg;
}

if (typeof document !== "undefined" && typeof window !== "undefined") {
  if (typeof document.addEventListener === "function") installMenuDismiss(document);
  document.addEventListener("toggle", (e) => {
    const details = e.target;
    if (!details?.matches?.("details.app-menu") || !details.open) return;
    bindDetailsMenu(details, document);
    const summary = details.querySelector("summary");
    const list = details.querySelector(".app-menu__list");
    if (!summary || !list) return;
    const r = summary.getBoundingClientRect();
    list.style.right = `${Math.max(8, window.innerWidth - r.right)}px`;
    list.style.left = "auto";
    const lh = list.offsetHeight || 160;
    if (r.bottom + 4 + lh > window.innerHeight && r.top - 4 - lh > 0) {
      list.style.top = "auto";
      list.style.bottom = `${window.innerHeight - r.top + 4}px`;
    } else {
      list.style.bottom = "auto";
      list.style.top = `${r.bottom + 4}px`;
    }
  }, true);
}

export { parseTs };

/**
 * Tabs of a screen in the ZUI pattern (z-tabs / z-tabs__tab, ARIA tablist) where each tab is a page of its own in the hash
 * (#/tarefas/complexas). Anchors, so the address can be opened and shared; the selected tab follows the route.
 * tabs: [{ id, label, href, count? }]; `active` = the id of the current tab; `panelId` = the id of the content that follows.
 * Arrows, Home and End move to a tab like the ZUI tabs do (zui tabs.js cannot be used: it toggles panels that are all here one).
 */
export function routeTabs({ label, tabs, active, panelId }) {
  const list = h("div", { class: "z-tabs app-route-tabs", role: "tablist", "aria-label": label },
    tabs.map((t) => h("a", { class: "z-tabs__tab", role: "tab", href: t.href, id: `${panelId}-tab-${t.id || "inicio"}`, "aria-controls": panelId,
      "aria-selected": (t.id || null) === (active || null) ? "true" : "false", tabindex: (t.id || null) === (active || null) ? "0" : "-1" },
      t.label, t.count === undefined || t.count === null ? null : h("span", { class: "app-sub" }, ` ${t.count}`))));
  list.addEventListener("keydown", (e) => {
    const all = Array.from(list.querySelectorAll('[role="tab"]'));
    const at = all.indexOf(e.target.closest ? e.target.closest('[role="tab"]') : null);
    if (at < 0) return;
    const to = e.key === "ArrowRight" ? (at + 1) % all.length : e.key === "ArrowLeft" ? (at - 1 + all.length) % all.length : e.key === "Home" ? 0 : e.key === "End" ? all.length - 1 : -1;
    if (to < 0) return;
    e.preventDefault();
    all[to].focus();
    all[to].click();
  });
  return list;
}
