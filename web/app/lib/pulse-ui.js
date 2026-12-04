// InfraPulse card (used by Hoje and by Infra & Quotas). One status element per row (state + level folded by statusOf:
// a stale or failed observation never shows a check), one age per card when every row shares the observation time.
import { h } from "./dom.js";
import { panel, blockError, empty } from "./ui.js";
import { status, statusOf, countBadge } from "./status-ui.js";
import { worstOkLevel, badStates, pulseHref } from "./pulse.js";

/** Common observed_at of every item, or null when they diverge (or any is missing). */
export function sharedObserved(items) {
  const ts = new Set((items || []).map((i) => i.observed_at || ""));
  return ts.size === 1 && !ts.has("") ? [...ts][0] : null;
}

function topStatus(items, shared) {
  const worst = worstOkLevel(items);
  const bad = badStates(items);
  const kind = bad.failed ? "fail" : worst === "red" ? "fail" : worst === "yellow" || bad.stale ? "warn" : worst === "green" ? "ok" : "unknown";
  const count = countBadge(bad.failed + bad.stale, bad.failed ? "fail" : "warn");
  return h("span", { class: "app-row" }, status({ kind, at: shared, showAge: !!shared }), count);
}

function row(item, shared) {
  const kind = statusOf({ state: item.state, level: item.level });
  return h("li", { "data-pulse": item.id },
    h("div", { class: "app-row" },
      h("a", { class: "app-link", href: pulseHref(item) }, item.label || item.id),
      h("span", { class: "app-grow" }),
      status({ kind, at: item.observed_at, showAge: !shared && !!item.observed_at })),
    h("span", { class: "app-sub" }, item.reason || "sem motivo informado"));
}

/** `result` is a loadAll block for /api/infra/summary. A failed block shows an error without taking the screen down. */
export function pulseCard(result, { id = "pulse" } = {}) {
  if (!result || !result.ok) return panel({ title: "Infraestrutura", id }, blockError("Resumo de infraestrutura indisponível", result && result.error));
  const items = result.data.items || [];
  const shared = sharedObserved(items);
  return panel({ title: "Infraestrutura", meta: items.length ? topStatus(items, shared) : null, id },
    items.length ? h("ul", { class: "app-items" }, items.map((i) => row(i, shared))) : empty("Sem itens."),
    h("p", { class: "app-sub" }, "Cada linha leva à sua aba em ", h("a", { class: "app-link", href: "#/infra" }, "Infra & Quotas"), "."));
}
