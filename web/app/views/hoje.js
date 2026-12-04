// Hoje: hero orbit with the real projects and infra, plus attention, approvals, cognitive load and incidents.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { toOrbit } from "../lib/orbit-map.js";
import { alertBox, panel, chip, levelChip, ageBadge, blockError, empty, kv, link } from "../lib/ui.js";
import { agoText } from "../lib/format.js";
import { pulseCard } from "../lib/pulse-ui.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.fastMs };

let selected = null; // the focus of the orbit survives refreshes; selecting only changes focus

export default {
  title: "Hoje",

  load() {
    return loadAll({
      today: () => api("today"),
      projects: () => api("projects"),
      infra: () => api("infra"),
      pulse: () => api("infra/summary"),
      jobs: () => api("jobs?state=requested"),
      proposals: () => api("tasks?status=proposta"),
      events: () => api("events?open=1&limit=200"),
    });
  },

  render(r, route, ctx) {
    const orbitHost = reuseOrbit(ctx.prev) || h("div", { class: "z-orbit", "data-z-seed": "cockpit-hoje" });
    const hero = h("section", { class: "app-hero", "aria-label": "Projetos e infraestrutura" }, orbitSlot(r, orbitHost));
    drawOrbit(orbitHost, r);
    return h("div", { class: "app-screen" },
      warningsBlock(r),
      hero,
      h("div", { class: "app-cols" }, pulseCard(r.pulse), attentionPanel(r), approvalsPanel(r), loadPanel(r), incidentsPanel(r)));
  },
};

function reuseOrbit(prev) {
  return prev ? prev.querySelector(".z-orbit") : null;
}

function orbitSlot(r, host) {
  if (!r.today.ok && !r.projects.ok) return blockError("Projetos indisponíveis", r.today.error || r.projects.error);
  return host;
}

async function drawOrbit(host, r) {
  const data = toOrbit({ today: r.today.data, projects: r.projects.ok ? r.projects.data.projects : [], infra: r.infra.data, selected });
  if (!r.today.ok && !r.projects.ok) return;
  try {
    const orbit = await import("/cockpit/zui/components/orbit.js");
    if (!host.__hoje) {
      host.__hoje = true;
      host.addEventListener("z-orbit:select", (e) => { selected = e.detail.id; });
      host.addEventListener("z-orbit:action", () => { /* the action is a link to the project detail; nothing to run */ });
    }
    const key = JSON.stringify(data);
    if (host.__last === key) return; // same JSON: no update(), so no animation and no flicker
    host.__last = key;
    orbit.update(host, data);
  } catch (err) {
    console.error("orbit", err);
    host.replaceChildren(alertBox("fail", "Não foi possível desenhar o painel", String(err && err.message || err)));
  }
}

function warningsBlock(r) {
  const out = [];
  if (r.today.ok) {
    for (const w of r.today.data.warnings || []) out.push(alertBox("warn", "Aviso", w));
    for (const a of r.today.data.database_alerts || []) out.push(alertBox("fail", "Banco crítico", typeof a === "string" ? a : `${a.label || a.id}: ${a.reason || "vermelho"}`));
    const n = (r.today.data.active || []).length;
    if (n > 3) out.push(alertBox("warn", "Regra dos 3 ativos", `Há ${n} projetos ativos; o combinado é no máximo 3. O resto vai para o parking lot.`));
  } else {
    out.push(blockError("Hoje indisponível", r.today.error));
  }
  return out.length ? h("div", { class: "z-stack z-gap-3" }, out) : null;
}

function attentionPanel(r) {
  const meta = r.today.ok ? ageBadge({ at: r.today.data.sampled_at, live: true }) : null;
  if (!r.projects.ok) return panel({ title: "Atenções", meta }, blockError("Projetos indisponíveis", r.projects.error));
  const rank = { red: 0, yellow: 1 };
  const items = r.projects.data.projects
    .filter((p) => p.rag === "red" || p.rag === "yellow")
    .sort((a, b) => rank[a.rag] - rank[b.rag] || Number(b.is_active) - Number(a.is_active) || a.slug.localeCompare(b.slug));
  const shown = items.slice(0, 8);
  const down = r.infra.ok ? [...((r.infra.data.services || {}).down || []).map((n) => ["Serviço parado", n]), ...(((r.infra.data.docker || {}).down || []).map((n) => ["Container parado", n]))] : [];
  const list = h("ul", { class: "app-items" },
    shown.map((p) => h("li", null,
      h("div", { class: "app-row" }, link(`#/portfolio/${encodeURIComponent(p.slug)}`, p.name || p.slug, { class: "app-link" }), levelChip(p.rag), p.is_active ? chip("active", "ativo") : null),
      h("span", { class: "app-sub" }, (p.rag_detail && p.rag_detail.reason) || "sem motivo informado"))),
    down.map(([what, name]) => h("li", null, h("div", { class: "app-row" }, link("#/infra", name, { class: "app-link" }), chip("warn", what)))));
  const more = items.length > shown.length ? h("p", { class: "app-sub" }, `+${items.length - shown.length} no `, link("#/portfolio", "Portfólio")) : null;
  return panel({ title: "Atenções", meta },
    shown.length || down.length ? list : empty("Nenhum projeto em atenção, nada parado."), more);
}

function approvalsPanel(r) {
  const jobs = r.jobs.ok ? r.jobs.data.jobs || [] : null;
  const tasks = r.proposals.ok ? r.proposals.data.tasks || [] : null;
  const err = !r.jobs.ok ? blockError("Jobs indisponíveis", r.jobs.error) : !r.proposals.ok ? blockError("Propostas indisponíveis", r.proposals.error) : null;
  const total = (jobs ? jobs.length : 0) + (tasks ? tasks.length : 0);
  const rows = [
    ...(jobs || []).map((j) => h("li", null, h("div", { class: "app-row" }, chip("info", `job ${j.kind}`), h("span", { class: "app-grow app-break" }, j.summary || `job #${j.id}`)),
      h("span", { class: "app-sub" }, `pedido por ${j.requested_by || "?"} ${agoText(j.requested_at)}`))),
    ...(tasks || []).map((t) => h("li", null, h("div", { class: "app-row" }, chip("info", "tarefa proposta"), h("span", { class: "app-grow app-break" }, `${t.code} ${t.title}`)),
      h("span", { class: "app-sub" }, `${t.project || "servidor"} · por ${t.proposed_by || "?"}`))),
  ];
  return panel({ title: "Aprovações pendentes", meta: total ? chip("warn", String(total)) : null },
    err, total ? h("ul", { class: "app-items" }, rows) : (err ? null : empty("Nada esperando aprovação.")),
    total ? h("p", { class: "app-sub" }, "Decidir em ", link("#/agentes", "Agentes"), ".") : null);
}

function loadPanel(r) {
  if (!r.today.ok) return panel({ title: "Carga cognitiva" }, blockError("Indisponível", r.today.error));
  const load = r.today.data.load || {};
  const parts = load.parts || {};
  const names = [["ativos", "Projetos ativos"], ["aprovacoes", "Aprovações pendentes"], ["incidentes", "Incidentes abertos"], ["sem_proxima_acao", "Ativos sem próxima ação"]];
  return panel({ title: "Carga cognitiva", meta: `${r.today.data.parking_lot_count ?? "?"} no parking lot` },
    h("div", { class: "app-metric app-num", "aria-label": `Carga total ${load.total ?? load.value ?? "sem dado"}` }, load.total ?? load.value ?? "—"),
    kv(names.map(([k, label]) => [label, parts[k] === undefined ? "sem dado" : String(parts[k])])));
}

function incidentsPanel(r) {
  if (!r.events.ok) return panel({ title: "Incidentes abertos" }, blockError("Eventos indisponíveis", r.events.error));
  const open = (r.events.data.events || []).filter((e) => (e.kind === "incident" || e.kind === "alert") && !e.resolved_at);
  const tone = { critical: "fail", warning: "warn", info: "info" };
  return panel({ title: "Incidentes abertos", meta: open.length ? chip("fail", String(open.length)) : chip("ok", "0") },
    open.length ? h("ul", { class: "app-items" }, open.map((e) => h("li", null,
      h("div", { class: "app-row" }, chip(tone[e.severity] || "neutral", e.severity || "?"), e.project ? link(`#/portfolio/${encodeURIComponent(e.project)}`, e.project, { class: "app-link" }) : null, h("span", { class: "app-sub" }, agoText(e.ts))),
      h("span", { class: "app-break" }, e.body)))) : empty("Nenhum incidente aberto."),
    h("p", { class: "app-sub" }, "Resolver em ", link("#/conhecimento", "Conhecimento"), "."));
}
