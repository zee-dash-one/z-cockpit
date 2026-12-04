// InfraPulse card (used by Hoje and by Infra & Quotas). Every row separates three things that must never be mixed:
// the STATE of the observation (own chip), the LEVEL of health (only when the state is ok) and the AGE of the last observation.
import { h } from "./dom.js";
import { chip, panel, ageBadge, blockError, empty } from "./ui.js";
import { pulseBadges, worstOkLevel, badStates, pulseHref } from "./pulse.js";

function topBadges(items) {
  const worst = worstOkLevel(items);
  const bad = badStates(items);
  const out = [];
  const tone = { green: ["ok", "ok"], yellow: ["warn", "atenção"], red: ["fail", "crítico"] }[worst];
  out.push(tone ? chip(tone[0], `pior nível: ${tone[1]}`) : chip("neutral", "sem nível avaliado"));
  if (bad.failed) out.push(chip("fail", `${bad.failed} com falha`));
  if (bad.stale) out.push(chip("warn", `${bad.stale} desatualizado${bad.stale === 1 ? "" : "s"}`));
  return h("span", { class: "app-row" }, out);
}

function row(item) {
  const b = pulseBadges(item);
  const observed = item.observed_at ? ageBadge({ at: item.observed_at, label: "" }) : chip("neutral", "sem observação");
  return h("li", { "data-pulse": item.id },
    h("div", { class: "app-row" },
      h("a", { class: "app-link", href: pulseHref(item) }, item.label || item.id),
      chip(b.stateTone, b.stateWord),
      b.levelTone ? chip(b.levelTone, b.levelWord) : null,
      h("span", { class: "app-grow" }),
      observed),
    h("span", { class: "app-sub" }, item.reason || "sem motivo informado"));
}

/** `result` is a loadAll block for /api/infra/summary. A failed block shows an error without taking the screen down. */
export function pulseCard(result, { id = "pulse" } = {}) {
  if (!result || !result.ok) return panel({ title: "Infraestrutura", id }, blockError("Resumo de infraestrutura indisponível", result && result.error));
  const items = result.data.items || [];
  return panel({ title: "Infraestrutura", meta: topBadges(items), id },
    items.length ? h("ul", { class: "app-items" }, items.map(row)) : empty("Sem itens."),
    h("p", { class: "app-sub" }, "Estado diz se a observação é recente; o nível só vale quando o estado é “em dia”. Cada linha leva à sua seção em ", h("a", { class: "app-link", href: "#/infra" }, "Infra & Quotas"), "."));
}
