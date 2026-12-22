// Notificações: alertas (#/notificacoes), canais (#/notificacoes/canais), regras e configuração (#/notificacoes/regras) e catálogo (#/notificacoes/catalogo).
// Leitura aberta; escrita (inclusive Ciente e dispensar) só do hil com sessão local. Contrato: server/api_alerts.py.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { panel, alertBox, blockError, empty } from "../lib/ui.js";
import { countBadge } from "../lib/status-ui.js";
import { REFRESH } from "../lib/config.js";
import * as A from "../lib/alerts-view.js";
import { alertItem, emptyAlerts, channelsPanel, settingsPanels, rulesPanel, catalogPanels, guide, apiOf } from "../lib/alerts-ui.js";
import { taskConversation } from "../lib/task-conversation.js";
import { followJob, runTask } from "../lib/job-toast.js";

export const refresh = { intervalMs: REFRESH.fastMs };

const session = () => api("auth/me", { redirectOn401: false });
const TABS = [["alertas", "Alertas", "#/notificacoes"], ["canais", "Canais", "#/notificacoes/canais"], ["regras", "Regras e configuração", "#/notificacoes/regras"], ["catalogo", "Catálogo", "#/notificacoes/catalogo"]];
const tabOf = (route) => (route && route.section && TABS.some((t) => t[0] === route.section) ? route.section : "alertas");
const filter = { state: "vivos", severity: "" };

export default {
  title: "Notificações",
  titleFor: (route) => (tabOf(route) === "alertas" ? "Notificações" : `Notificações · ${TABS.find((t) => t[0] === tabOf(route))[1]}`),

  load(route) {
    const tab = tabOf(route);
    if (tab === "canais") return loadAll({ channels: () => api("alert-channels"), deliveries: () => api("alert-deliveries?limit=200"), session });
    if (tab === "regras") return loadAll({ settings: () => api("alerts/settings"), rules: () => api("notify-rules"), channels: () => api("alert-channels"), catalog: () => api("alerts/catalog"), routines: () => api("routines"), session });
    if (tab === "catalogo") return loadAll({ catalog: () => api("alerts/catalog") });
    return loadAll({ alerts: () => api("alerts?include_dismissed=true&limit=500"), deliveries: () => api("alert-deliveries?limit=500"), channels: () => api("alert-channels"), routines: () => api("routines"), session });
  },

  render(r, route, ctx) {
    const tab = tabOf(route);
    const body = { alertas: alertsPage, canais: channelsPage, regras: rulesPage, catalogo: catalogPage }[tab](r, ctx);
    return h("div", { class: "app-screen" }, tabBar(tab), h("div", { class: "z-stack z-gap-3", "data-tab": tab }, body));
  },
};

function tabBar(active) {
  return h("nav", { class: "app-tabs", "aria-label": "Abas de Notificações" }, TABS.map(([id, label, href]) => h("a", { class: "app-tab", href, "aria-current": id === active ? "page" : null }, label)));
}

const okData = (b, key, dflt) => (b && b.ok && b.data && b.data[key] !== undefined ? b.data[key] : dflt);

function access(res) {
  const a = A.writeAccess(res);
  const n = A.accessNotice(a.reason);
  return { access: a, notice: n ? alertBox("warn", n.title, n.text) : null };
}

// ---------------------------------------------------------------- alertas

function alertsPage(r, ctx) {
  if (!r.alerts.ok) return [blockError("Alertas indisponíveis", r.alerts.error), guide()];
  const { access: acc, notice } = access(r.session);
  const alerts = r.alerts.data.alerts || [];
  const clock = r.alerts.data.clock;
  const live = A.liveSummary(r.alerts.data.live_counts);
  const channels = new Map(okData(r.channels, "channels", []).map((c) => [c.id, c]));
  const routineNames = new Map(okData(r.routines, "routines", []).map((x) => [x.id, x.name]));
  const delivs = okData(r.deliveries, "deliveries", []);
  const byAlert = A.groupDeliveries(delivs);
  const focus = A.alertParam(typeof location !== "undefined" ? location.hash : "");
  const slot = h("div", { class: "z-stack z-gap-2", "data-slot": "access", role: "status" });
  const listSlot = h("div", { class: "z-stack z-gap-2", "data-slot": "alerts" });
  const info = h("span", { class: "app-sub", "aria-live": "polite" });

  const onAct = async (what, a) => {
    const deps = { api: await apiOf({}) };
    if (what === "agent") {
      const res = await A.taskForAlert(a.id, deps);
      if (!res.ok) {
        const n = A.sessionNoticeFor(res);
        if (n) { slot.replaceChildren(alertBox("warn", n.title, n.text)); return; }
        ctx.notify("fail", "Não deu para chamar o agente", res.text || "O servidor recusou.");
        return;
      }
      const task = res.data.task;
      let reports = [];
      try { reports = (await deps.api(`tasks/${task.id}/reports?conversation=true`, { redirectOn401: false })).reports || []; } catch (_) { reports = []; }
      const latest = reports.length ? reports.reduce((best, r) => (r.job_id > best.job_id ? r : best)) : null;
      const job = latest ? { id: latest.job_id, state: latest.state, report: latest.report, ended_at: latest.ended_at, requested_at: latest.requested_at, payload: { agent: latest.agent, tier: latest.tier, task_id: task.id } } : null;
      await taskConversation({
        task, job, agent: latest?.agent || "", api: deps.api, runTask, follow: followJob,
        sync: () => ctx.reload(),
      });
      return;
    }
    const res = what === "ack" ? await A.ackAlert(a.id, deps) : await A.dismissAlert(a.id, deps);
    if (res.ok) { ctx.notify("ok", what === "ack" ? "Ciente registrado" : "Alerta dispensado", a.title); ctx.reload(); return; }
    const n = A.sessionNoticeFor(res);
    if (n) { slot.replaceChildren(alertBox("warn", n.title, n.text)); return; }
    ctx.notify("fail", "Não deu certo", res.text || "O servidor recusou.");
  };

  const draw = () => {
    const list = A.filterAlerts(alerts, filter);
    info.textContent = `${list.length} alerta(s) na lista`;
    listSlot.replaceChildren(list.length ? h("ul", { class: "app-items", "data-slot": "alert-list" }, list.map((a) => alertItem({ alert: a, deliveries: byAlert.get(a.id) || [], channels, routineNames, access: acc, onAct, open: a.id === focus })))
      : emptyAlerts(clock, alerts.length > 0));
  };
  const sel = (label, key, options) => {
    const s = h("select", { "aria-label": label }, options.map(([v, t]) => h("option", { value: v }, t)));
    s.value = filter[key];
    s.addEventListener("change", () => { filter[key] = s.value; draw(); });
    return h("span", { class: "z-input z-select" }, s);
  };
  const filters = h("div", { class: "app-actions", role: "group", "aria-label": "Filtros dos alertas" }, sel("Estado", "state", A.STATE_FILTERS), sel("Severidade", "severity", [["", "todas as severidades"], ...A.SEVERITIES.map((s) => [s, A.severityWord(s)])]));
  draw();
  const stuck = A.stuckDeliveries(delivs);
  const cn = A.clockNote(clock);
  return [
    notice,
    slot,
    cn.kind === "ok" ? h("p", { class: "app-sub", "data-slot": "clock" }, cn.text) : alertBox("warn", cn.kind === "stalled" ? "Relógio parado" : "Relógio sem batida", cn.text),
    stuck.length ? alertBox("warn", "Entregas pendentes há tempo", `${stuck.length} entrega(s) pendente(s) há mais de ${A.STUCK_MIN} min. O passo de entrega (\`python -m server.notify --deliver\`) pode estar desligado: sem ele nada sai por Telegram nem e-mail.`) : null,
    panel({ title: "Alertas", meta: countBadge(live.total, live.critico ? "fail" : "warn") }, h("p", { class: "app-sub", "data-slot": "live" }, live.total ? `${live.aberto} aberto(s) e ${live.reconhecido} reconhecido(s)${live.critico ? `, ${live.critico} crítico(s)` : ""}.` : "Nenhum alerta vivo."), filters, info, listSlot),
    guide(),
  ];
}

// ---------------------------------------------------------------- canais

function channelsPage(r, ctx) {
  if (!r.channels.ok) return [blockError("Canais indisponíveis", r.channels.error), guide()];
  const { access: acc, notice } = access(r.session);
  return [notice, ...channelsPanel({ channels: r.channels.data.channels || [], deliveries: okData(r.deliveries, "deliveries", []), access: acc, ctx }), guide()];
}

// ---------------------------------------------------------------- regras e configuração

function rulesPage(r, ctx) {
  const { access: acc, notice } = access(r.session);
  const catalog = r.catalog.ok ? r.catalog.data : null;
  const out = [notice];
  if (!catalog) out.push(blockError("Catálogo indisponível", r.catalog.error, "Sem o catálogo a tela não sabe os tipos de alerta; regras e reaviso por tipo ficam de fora."));
  const channels = okData(r.channels, "channels", []);
  const routines = okData(r.routines, "routines", []);
  if (r.rules.ok && catalog && r.channels.ok) out.push(...rulesPanel({ rules: r.rules.data.rules || [], catalog, channels, routines, access: acc, ctx }));
  else if (!r.rules.ok) out.push(blockError("Regras indisponíveis", r.rules.error));
  else if (!r.channels.ok) out.push(blockError("Canais indisponíveis", r.channels.error, "As regras apontam para canais; sem a lista não dá para editar."));
  if (!r.routines.ok) out.push(alertBox("warn", "Rotinas indisponíveis", "Sem a lista de rotinas, regras e silêncios por rotina ficam sem opções."));
  if (r.settings.ok) out.push(h("div", { class: "z-stack z-gap-2", "data-slot": "settings" }, ...settingsPanels({ settings: r.settings.data, kinds: catalog ? catalog.kinds : {}, routines, access: acc, ctx })));
  else out.push(blockError("Configuração indisponível", r.settings.error));
  out.push(guide());
  return out;
}

// ---------------------------------------------------------------- catálogo

function catalogPage(r) {
  if (!r.catalog.ok) return [blockError("Catálogo indisponível", r.catalog.error), panel({ title: "Ainda não implementados" }, h("ul", { class: "app-items", "data-slot": "not-implemented" }, A.notImplementedList(null).map((n) => h("li", null, h("strong", { class: "app-mono" }, n.name), h("span", { class: "app-sub app-break" }, n.reason))))), guide()];
  return [...catalogPanels(r.catalog.data), guide()];
}
