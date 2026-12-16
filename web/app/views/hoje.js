// Hoje: hero orbit with the real projects and infra, plus attention, approvals, cognitive load and incidents.
// Loaded lazily so the pure helpers can be imported by the node tests.
const api = (...args) => import("/cockpit/lib/cockpit-api.js").then((m) => m.api(...args));
import { h, icon } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { toOrbit } from "../lib/orbit-map.js";
import { alertBox, panel, blockError, empty, link } from "../lib/ui.js";
import { status, statusOfLevel, countBadge } from "../lib/status-ui.js";
import { agoText, pctText } from "../lib/format.js";
import { fillTodayFromSnapshot, snapshotAgeText, snapshotAgeS } from "../lib/snapshot.js";
import { workingList, sinceText } from "../lib/active-agents.js";
import { pulseCard } from "../lib/pulse-ui.js";
import { REFRESH } from "../lib/config.js";
import { ACTIVE_LIMIT } from "../lib/portfolio-view.js";
import { refNode } from "../lib/refs.js";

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
      agentJobs: () => api("jobs?limit=100"),
      agentQuota: () => api("agents/overview"),
      proposals: () => api("tasks?status=proposta"),
      events: () => api("events?open=1&limit=200"),
    }).then((blocks) => fillTodayFromSnapshot(blocks));
  },

  render(r, route, ctx) {
    const orbitHost = reuseOrbit(ctx.prev) || h("div", { class: "z-orbit", "data-z-seed": "cockpit-hoje" });
    const hero = h("section", { class: "app-hero", "aria-label": "Projetos e infraestrutura" }, orbitSlot(r, orbitHost));
    drawOrbit(orbitHost, r);
    mountTodayAlertsIcon(r, ctx && ctx.notify);
    return h("div", { class: "app-screen" },
      snapshotBanner(r),
      r.today.ok ? null : blockError("Hoje indisponível", r.today.error),
      hero,
      h("div", { class: "app-cols" }, pulseCard(r.pulse), attentionPanel(r), approvalsPanel(r), agentsPanel(r), loadPanel(r), incidentsPanel(r)));
  },
};

/** API down but snapshot.json served by nginx: say so, with the real age of the file. */
function snapshotBanner(r) {
  if (!r.snapshot || !r.snapshot.ok) return null;
  const age = snapshotAgeS(r.snapshot.data);
  return alertBox("warn", "Servidor fora do ar",
    `Mostrando o snapshot de ${snapshotAgeText(r.snapshot.data)}. Os números podem estar velhos; nada aqui é leitura ao vivo.` +
    (age !== null && age > 3600 ? " O timer de coleta também pode estar parado." : ""));
}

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

/** Filters out duplicate/stale generic warnings (critical DBs, old active-limit warnings handled by ACTIVE_LIMIT). */
export function dedupeTodayWarnings(today) {
  const warnings = (today && today.warnings) || [];
  const hasDbAlerts = ((today && today.database_alerts) || []).length > 0;
  return warnings.filter((w) => {
    const s = String(w || "");
    if (hasDbAlerts && s.startsWith("Banco crítico em vermelho:")) return false;
    if (s.includes("projetos ativos (limite recomendado:")) return false;
    return true;
  });
}

/** Collects all screen-level alerts for Hoje without pushing page content down. */
export function collectTodayAlerts(r) {
  const out = [];
  if (!r || !r.today || !r.today.ok) return out;
  for (const w of dedupeTodayWarnings(r.today.data)) out.push({ tone: "warn", title: "Aviso", text: w });
  for (const a of r.today.data.database_alerts || []) {
    out.push({ tone: "fail", title: "Banco crítico", text: typeof a === "string" ? a : `${a.label || a.id}: ${a.reason || "vermelho"}` });
  }
  for (const a of r.today.data.secret_alerts || []) {
    out.push({ tone: "fail", title: "Segredo crítico", text: `${a.project} · ${a.env}/${a.key}: ${a.reason || "ausente ou vencido"}` });
  }
  const n = (r.today.data.active || []).length;
  if (n > ACTIVE_LIMIT) {
    out.push({ tone: "warn", title: `Regra dos ${ACTIVE_LIMIT} ativos`, text: `Há ${n} projetos ativos; o combinado é no máximo ${ACTIVE_LIMIT}. O resto vai para o parking lot.` });
  }
  return out;
}

/** Compact "!" alert trigger button mounted in the top header next to the bell. Clicking opens a dismissible toast. */
export function buildAlertsTrigger(alerts, notifyFn) {
  if (!alerts.length) return null;
  const worstTone = alerts.some((a) => a.tone === "fail") ? "fail" : "warn";
  const count = alerts.length;
  const label = count === 1 ? "1 alerta nesta tela" : `${count} alertas nesta tela`;
  const lines = alerts.map((a) => `• ${a.title}: ${a.text}`).join("\n");
  return h("button", {
    type: "button",
    class: "bell__btn",
    "data-tone": worstTone,
    "aria-label": label,
    title: label,
    onclick: () => notifyFn && notifyFn(worstTone, label, lines),
  },
    icon("M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z", "M12 8v5", "M12 16h.01"),
    h("span", { class: "bell__count" }, String(count)));
}

function mountTodayAlertsIcon(r, notifyFn) {
  const slot = typeof document !== "undefined" && document.getElementById("page-alerts");
  if (!slot) return;
  const btn = buildAlertsTrigger(collectTodayAlerts(r), notifyFn);
  if (btn) slot.replaceChildren(btn);
  else slot.replaceChildren();
}

export function warningsBlock(r) {
  const out = [];
  if (r.today.ok) {
    for (const a of collectTodayAlerts(r)) out.push(alertBox(a.tone, a.title, a.text));
  } else {
    out.push(blockError("Hoje indisponível", r.today.error));
  }
  return out.length ? h("div", { class: "z-stack z-gap-3" }, out) : null;
}

function attentionPanel(r) {
  const fromSnapshot = !!(r.snapshot && r.snapshot.ok);
  const meta = r.today.ok ? status({ kind: fromSnapshot ? "stale" : "ok", at: r.today.data.sampled_at, live: !fromSnapshot }) : null;
  if (!r.projects.ok) return panel({ title: "Atenções", meta }, blockError("Projetos indisponíveis", r.projects.error));
  const rank = { red: 0, yellow: 1 };
  const items = r.projects.data.projects
    .filter((p) => p.rag === "red" || p.rag === "yellow")
    .sort((a, b) => rank[a.rag] - rank[b.rag] || Number(b.is_active) - Number(a.is_active) || a.slug.localeCompare(b.slug));
  const shown = items.slice(0, 5);
  const down = r.infra.ok ? [...((r.infra.data.services || {}).down || []).map((n) => ["Serviço parado", n]), ...(((r.infra.data.docker || {}).down || []).map((n) => ["Container parado", n]))] : [];
  const room = Math.max(0, 5 - shown.length);
  const downShown = down.slice(0, room);
  const list = h("ul", { class: "app-items" },
    shown.map((p) => h("li", null,
      h("div", { class: "app-row" }, status({ ...{ kind: statusOfLevel(p.rag) }, showAge: false }), link(`#/portfolio/${encodeURIComponent(p.slug)}`, p.name || p.slug, { class: "app-link" })),
      h("span", { class: "app-sub" }, (p.rag_detail && p.rag_detail.reason) || "sem motivo informado"))),
    downShown.map(([what, name]) => h("li", null, h("div", { class: "app-row" }, status({ kind: "warn", showAge: false }), link("#/infra", name, { class: "app-link" })), h("span", { class: "app-sub" }, what))));
  const more = items.length > shown.length || down.length > downShown.length ? h("p", { class: "app-sub" }, link("#/portfolio", "Ver todas", { class: "app-link" })) : null;
  return panel({ title: "Atenções", meta },
    shown.length || down.length ? list : empty("Nenhum projeto em atenção, nada parado."), more);
}

function approvalsPanel(r) {
  const jobs = r.jobs.ok ? r.jobs.data.jobs || [] : null;
  const tasks = r.proposals.ok ? r.proposals.data.tasks || [] : null;
  const err = !r.jobs.ok ? blockError("Jobs indisponíveis", r.jobs.error) : !r.proposals.ok ? blockError("Propostas indisponíveis", r.proposals.error) : null;
  const total = (jobs ? jobs.length : 0) + (tasks ? tasks.length : 0);
  const rows = [
    ...(jobs || []).map((j) => h("li", null, `Job ${j.kind}: ${j.summary || `#${j.id}`}`)),
    ...(tasks || []).map((t) => h("li", null, `Tarefa proposta: ${t.title}`)),
  ].slice(0, 3);
  return panel({ title: "Aprovações pendentes", meta: countBadge(total) },
    err, total ? h("ul", { class: "app-items" }, rows) : (err ? null : empty("Nada esperando aprovação.")),
    total ? h("p", { class: "app-sub" }, link("#/agentes/fila", "Abrir a fila", { class: "app-link" }), " · ", link("#/agentes/propostas", "Ver propostas", { class: "app-link" })) : null);
}

const WORK_WORD = { running: "Trabalhando", queued: "Na fila" };
const WINDOW_WORD = { daily: "diário", weekly: "semanal", monthly: "mensal" };

/** Agents working right now, across every project (same source as the robot button in the header). */
function agentsPanel(r) {
  if (!r.agentJobs.ok) return panel({ title: "Agentes trabalhando" }, blockError("Jobs indisponíveis", r.agentJobs.error));
  const rows = workingList(r.agentJobs.data.jobs || [], r.agentQuota.ok ? r.agentQuota.data.quota || [] : []);
  const items = rows.slice(0, 4).map((x) => h("li", null,
    h("div", { class: "app-row" }, h("strong", null, x.agent), h("span", { class: "app-sub" }, WORK_WORD[x.group] || x.group), h("span", { class: "app-grow" }),
      x.group === "running" ? h("span", { class: "app-sub" }, `há ${sinceText(x.since, Date.now())}`) : null),
    h("span", { class: "app-break" }, "Tarefa ", refNode(x.task), " · ", link("#/agentes/fila", "fila", { class: "app-link" })),
    h("span", { class: "app-sub" }, x.limit ? `Limite: ${pctText(x.limit.pct)} usado (${x.limit.metric}, ${WINDOW_WORD[x.limit.window] || x.limit.window})` : "Limite: sem medição para este agente")));
  return panel({ title: "Agentes trabalhando", meta: countBadge(rows.length) },
    rows.length ? h("ul", { class: "app-items" }, items) : empty("Nenhum agente trabalhando agora."),
    rows.length > items.length ? h("p", { class: "app-sub" }, `… e mais ${rows.length - items.length}`) : null,
    h("p", { class: "app-sub" }, link("#/agentes/fila", "Abrir a fila", { class: "app-link" })));
}

function loadPanel(r) {
  if (!r.today.ok) return panel({ title: "Carga cognitiva" }, blockError("Indisponível", r.today.error));
  const load = r.today.data.load || {};
  const parts = load.parts || {};
  const names = [["ativos", "Projetos ativos"], ["aprovacoes", "Aprovações pendentes"], ["incidentes", "Incidentes abertos"], ["sem_proxima_acao", "Ativos sem próxima ação"]];
  const detail = names.map(([k, label]) => `${label}: ${parts[k] === undefined ? "sem dado" : parts[k]}`).join("; ");
  const total = load.total ?? load.value;
  const word = load.label || load.word || load.level || "";
  return panel({ title: "Carga cognitiva" },
    h("div", { class: "app-numcard", title: detail, "aria-label": `Carga total ${total ?? "sem dado"}${word ? `, ${word}` : ""}` },
      h("span", { class: "app-numcard__n" }, total ?? "—"),
      word ? h("span", { class: "app-numcard__label" }, String(word)) : null));
}

function incidentsPanel(r) {
  if (!r.events.ok) return panel({ title: "Incidentes abertos" }, blockError("Eventos indisponíveis", r.events.error));
  const open = (r.events.data.events || []).filter((e) => (e.kind === "incident" || e.kind === "alert") && !e.resolved_at);
  const kind = { critical: "fail", warning: "warn" };
  const shown = open.slice(0, 3);
  return panel({ title: "Incidentes abertos", meta: countBadge(open.length, "fail") },
    open.length ? h("ul", { class: "app-items" }, shown.map((e) => h("li", null,
      h("div", { class: "app-row" }, status({ kind: kind[e.severity] || "unknown", showAge: false, words: e.severity || undefined }), e.project ? link(`#/portfolio/${encodeURIComponent(e.project)}`, e.project, { class: "app-link" }) : null, h("span", { class: "app-sub" }, agoText(e.ts))),
      h("span", { class: "app-break" }, e.body))))
      : h("div", { class: "app-row" }, status({ kind: "ok", showAge: false }), h("span", null, "Nenhum incidente aberto")),
    open.length ? h("p", { class: "app-sub" }, link("#/conhecimento/incidentes", "Ver todos", { class: "app-link" })) : null);
}
