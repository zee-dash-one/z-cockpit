// Rotinas: lista (#/rotinas), visão geral da pipe (#/rotinas/pipe) e a página da rotina (#/rotinas/<id>).
// Leitura aberta; escrita só do hil com sessão local (padrão do painel de permissões). Contrato: server/api_routines.py.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll } from "../lib/errors.js";
import { panel, alertBox, blockError, empty, button, link, withBusy, confirmDialog } from "../lib/ui.js";
import { filterSelect } from "../lib/crud.js";
import { searchBox, makeViewStore, installSlashShortcut } from "../lib/smart-search.js";
import { flowState, countBadge } from "../lib/status-ui.js";
import { agoText, dateTimeText } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";
import * as R from "../lib/routines-view.js";
import { routineForm, rulesPanel, runItem, eventItem, timelinePanel, lastRunStatus, guide, apiOf, routineActionButtons, routineScripts } from "../lib/routines-ui.js";

export const refresh = { intervalMs: REFRESH.fastMs };

const session = () => api("auth/me", { redirectOn401: false });
const routeKind = (route) => (route && route.section === "pipe" ? "pipe" : route && route.slug && /^\d+$/.test(route.slug) ? "detail" : "list");
const pipeFilter = { routine: "", kind: "", severity: "", page: 0 };
const listStore = makeViewStore("cockpit.rotinas.list", { name: "", id: "", project: "", status: "" });
const listStorage = () => { try { return sessionStorage; } catch (_) { return null; } };
const STATUS_OPTIONS = [
  { value: "", label: "todos" },
  { value: "ativa", label: "ativa" },
  { value: "pausada", label: "pausada" },
  { value: "pausada por falhas", label: "pausada por falhas" },
  { value: "desligada", label: "desligada" },
];

export default {
  title: "Rotinas",
  titleFor: (route) => (routeKind(route) === "pipe" ? "Rotinas · Pipe" : routeKind(route) === "detail" ? `Rotina ${route.slug}` : "Rotinas"),

  load(route) {
    const kind = routeKind(route);
    if (kind === "pipe") return loadAll({ events: () => api("pipeline-events?limit=500"), routines: () => api("routines"), catalog: () => api("routines/catalog") });
    if (kind === "detail") {
      const id = encodeURIComponent(route.slug);
      return loadAll({ routine: () => api(`routines/${id}`), runs: () => api(`routines/${id}/runs?limit=100`), events: () => api(`pipeline-events?routine_id=${id}&limit=200`),
        catalog: () => api("routines/catalog"), settings: () => api("routines/settings"), globalRules: () => api("gate-rules?scope=global"), openRuns: () => api("routines/runs?limit=200"), session });
    }
    return loadAll({ routines: () => api("routines"), runs: () => api("routines/runs?limit=500"), globalRules: () => api("gate-rules?scope=global"), catalog: () => api("routines/catalog"),
      settings: () => api("routines/settings"), automation: () => api("knowledge/automation"), session });
  },

  render(r, route, ctx) {
    const kind = routeKind(route);
    const body = kind === "pipe" ? pipePage(r, ctx) : kind === "detail" ? detailPage(r, route, ctx) : listPage(r, ctx);
    return h("div", { class: "app-screen" }, tabBar(kind), h("div", { class: "z-stack z-gap-3", "data-tab": kind }, body));
  },
};

function tabBar(active) {
  const tabs = [{ id: "list", label: "Rotinas", href: "#/rotinas" }, { id: "pipe", label: "Pipe", href: "#/rotinas/pipe" }];
  return h("nav", { class: "app-tabs", "aria-label": "Abas de Rotinas" }, tabs.map((t) => h("a", { class: "app-tab", href: t.href, "aria-current": t.id === active || (active === "detail" && t.id === "list") ? "page" : null }, t.label)));
}

const okData = (b, key, dflt) => (b && b.ok && b.data && b.data[key] !== undefined ? b.data[key] : dflt);
const catalogOf = (b) => (b && b.ok ? b.data : R.CATALOG_FALLBACK);
const catalogNote = (b) => (b && b.ok ? null : alertBox("warn", "Vocabulário do servidor indisponível", "Usando uma cópia mínima (só a ação despachar_tarefas, sem regras). Recarregue para tentar de novo."));

function accessBlock(res) {
  const access = R.writeAccess(res);
  const notice = R.accessNotice(access.reason);
  return { access, notice: notice ? alertBox("warn", notice.title, notice.text) : null };
}

// ---------------------------------------------------------------- lista

function emptyState(r) {
  const routines = okData(r.routines, "routines", []);
  const runs = okData(r.runs, "runs", []);
  const clock = R.clockHint(routines, runs);
  return panel({ title: "Nenhuma rotina ainda" },
    h("p", null, "Uma rotina é um agendamento: \"a cada manhã às 07h, despache as tarefas prontas\". Ela não executa nada sozinha; quando vence, cria um job pelo caminho de sempre, e o portão de regras decide antes se pode, se precisa de aprovação ou se pula."),
    alertBox(clock.kind === "late" ? "warn" : "info", "Relógio", `${clock.text} O relógio (tick) é um timer de 1 minuto no servidor; enquanto ele estiver desligado, nenhuma rotina dispara.`, { role: "status" }),
    h("p", { class: "app-sub" }, "Crie a primeira rotina abaixo (só o hil, com a senha do cockpit ativa). Veja \"Como funciona\" para o passo a passo."));
}

function routineRow(rt, last, runs, globalRules, now, access, ctx) {
  const st = R.routineState(rt);
  const lim = R.dailyLimit(rt, globalRules);
  return h("li", { "data-routine": rt.id },
    h("div", { class: "app-row" }, link(`#/rotinas/${rt.id}`, rt.name, { class: "app-link app-mono" }), h("span", { class: "app-sub app-mono" }, `#${rt.id}`), flowState(st.words, st.tone), h("span", { class: "app-sub" }, `dono: ${rt.owner}`),
      rt.fail_streak ? flowState(`${rt.fail_streak} falha(s) seguida(s)`, "warn") : null),
    h("span", { class: "app-sub app-break" }, rt.description || "Resumo a documentar"),
    routineScripts(rt),
    h("span", { class: "app-sub app-break" }, `${R.triggerText(rt.trigger)} · ação ${R.actionText(rt.action)}`),
    h("div", { class: "app-row" }, h("span", { class: "app-sub" }, `Próximo: ${R.nextDueText(rt, now)}`), h("span", { class: "app-sub" }, "Último:"), lastRunStatus(last),
      h("span", { class: "app-sub" }, R.usageText(R.usedToday(runs, rt, now), lim))),
    st.detail ? h("span", { class: "app-sub app-break" }, st.detail) : null,
    last && last.reason ? h("span", { class: "app-sub app-break" }, `${R.DECISION_WORD[last.decision] || last.decision || ""}${last.reason ? `: ${last.reason}` : ""}`) : null,
    routineActionButtons({ routine: rt, access, ctx }));
}

function newRoutinePanel(r, ctx, access) {
  const catalog = catalogOf(r.catalog);
  const names = okData(r.routines, "routines", []).map((x) => x.name);
  const slot = h("div", { class: "z-stack z-gap-2", "data-slot": "new-access", role: "status" });
  const f = routineForm({ routine: null, catalog, names, disabled: !access.allowed,
    onSave: async (body, showErrors) => {
      const res = await R.saveRoutine(body, { api: await apiOf({}), known: f.knownFields() });
      if (res.ok) { ctx.notify("ok", "Rotina criada", body.name); if (res.data && res.data.id) location.hash = `#/rotinas/${res.data.id}`; else ctx.reload(); return; }
      const n = R.sessionNoticeFor(res);
      if (n) { slot.replaceChildren(alertBox("warn", n.title, n.text)); for (const c of f.controls) c.setAttribute("disabled", ""); return; }
      showErrors(res.fields, res.text);
    } });
  return h("details", { class: "app-kn-group", "data-slot": "new-routine" }, h("summary", { class: "app-kn-head" }, h("strong", null, "Nova rotina")),
    h("div", { class: "z-stack z-gap-3 app-guide-body" }, slot, f.el));
}

function settingsPanel(b) {
  if (!b || !b.ok) return panel({ title: "Concorrência e padrões" }, blockError("Padrões indisponíveis", b && b.error));
  const s = b.data;
  return panel({ title: "Concorrência e padrões globais", meta: "somente leitura" }, h("ul", { class: "app-items", "data-slot": "settings" }, [
    `Jobs de agente ao mesmo tempo: ${s.max_agent_jobs}`, `Scripts ao mesmo tempo: ${s.max_script_jobs}`, `Timeout sem batimento: ${s.heartbeat_timeout_min} min`,
    `Novas tentativas: até ${s.max_retries}, esperas ${R.retryText(s.retry_delays_min)} min`, `Disparos por volta do relógio: até ${s.max_fires_per_tick}`].map((t) => h("li", null, h("span", { class: "app-sub" }, t)))));
}

function listPage(r, ctx) {
  const now = Date.now();
  if (!r.routines.ok) return [blockError("Rotinas indisponíveis", r.routines.error), guide()];
  const routines = r.routines.data.routines || [];
  const runs = okData(r.runs, "runs", []);
  const globalRules = okData(r.globalRules, "rules", []);
  const last = R.lastRunByRoutine(runs);
  const { access, notice } = accessBlock(r.session);
  const clock = R.clockHint(routines, runs, now);
  const projectsReady = !!(r.automation && r.automation.ok);
  const projectsById = projectsReady ? R.routineProjects(r.automation.data) : new Map();
  const knownProjects = [...new Set([...projectsById.values()].flat())].sort((a, b) => a.localeCompare(b));
  const hasUnassigned = projectsReady && routines.some((rt) => !(projectsById.get(rt.id) || []).length);
  const view = listStore.load(listStorage());
  if (!projectsReady) view.project = "";
  const slot = h("div", { class: "z-stack z-gap-2", "data-slot": "routines" });
  const count = h("span", { class: "app-sub", "aria-live": "polite" });
  const draw = () => {
    const shown = R.filterRoutines(routines, view, projectsById);
    const sorted = [...shown].sort((a, b) => (R.routineState(b).tone ? 1 : 0) - (R.routineState(a).tone ? 1 : 0) || a.name.localeCompare(b.name));
    count.textContent = `${shown.length} de ${routines.length}`;
    slot.replaceChildren(shown.length
      ? h("ul", { class: "app-items" }, sorted.map((rt) => routineRow(rt, last.get(rt.id), runs, globalRules, now, access, ctx)))
      : empty("Nenhuma rotina com esses filtros."));
  };
  const set = (patch) => { Object.assign(view, patch); listStore.save(listStorage(), view); draw(); };
  const nameBox = searchBox({ id: "rotinas-nome", value: view.name, placeholder: "nome da rotina", onInput: (name) => set({ name }) });
  nameBox.setAttribute("aria-label", "Nome");
  const idBox = searchBox({ id: "rotinas-id", value: view.id, placeholder: "11", onInput: (id) => set({ id: id.trim() }) });
  idBox.setAttribute("aria-label", "Id");
  idBox.setAttribute("inputmode", "numeric");
  installSlashShortcut(() => (nameBox.isConnected !== false ? nameBox : null));
  draw();
  const projectFilter = filterSelect({ label: "Projeto", value: view.project, onChange: (project) => set({ project }), options: projectsReady
    ? [{ value: "", label: "todos" }, ...(hasUnassigned ? [{ value: "__none", label: "sem projeto" }] : []), ...knownProjects.map((slug) => ({ value: slug, label: slug }))]
    : [{ value: "", label: "indisponível" }] });
  const statusFilter = filterSelect({ label: "Status", value: view.status, onChange: (status) => set({ status }), options: STATUS_OPTIONS });
  if (!projectsReady) projectFilter.querySelector("select").disabled = true;
  const filters = h("div", { class: "app-toolbar app-filters", role: "group", "aria-label": "Filtros das rotinas" },
    h("div", { class: "z-field app-filters__search" }, h("label", { class: "z-field__label", for: "rotinas-nome" }, "Nome"), h("span", { class: "z-input" }, nameBox)),
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: "rotinas-id" }, "Id"), h("span", { class: "z-input" }, idBox)),
    projectFilter,
    statusFilter,
    button("Limpar filtros", { onclick: () => {
      nameBox.value = "";
      idBox.value = "";
      for (const sel of [projectFilter, statusFilter]) { const node = sel.querySelector("select"); if (node && !node.disabled) node.value = ""; }
      set({ name: "", id: "", project: "", status: "" });
    } }));
  return [
    notice,
    catalogNote(r.catalog),
    r.automation && r.automation.ok ? null : alertBox("warn", "Projetos indisponíveis", "O filtro de projeto usa o catálogo de scripts. Nome, id e status continuam."),
    routines.length ? (clock.kind === "late" ? alertBox("warn", "Relógio parado?", clock.text) : h("p", { class: "app-sub", "data-slot": "clock" }, clock.text)) : emptyState(r),
    routines.length ? panel({ title: "Rotinas", meta: countBadge(routines.length, "neutral") }, filters, h("div", { class: "app-row" }, count), slot) : null,
    !r.runs.ok ? blockError("Disparos indisponíveis", r.runs.error) : null,
    newRoutinePanel(r, ctx, access),
    r.globalRules.ok ? rulesPanel({ title: "Regras globais", routineId: null, rules: globalRules, catalog: catalogOf(r.catalog), access, ctx, note: "Valem para toda rotina que não tenha regra própria do mesmo tipo." }) : blockError("Regras globais indisponíveis", r.globalRules.error),
    settingsPanel(r.settings),
    guide(),
  ];
}

// ---------------------------------------------------------------- página da rotina

function facts(rt, runs, last, globalRules, settings, now) {
  const lim = R.dailyLimit(rt, globalRules);
  const rows = [
    ["Dono", rt.owner], ["Gatilho", R.triggerText(rt.trigger)], ["Ação", `${R.actionText(rt.action)} ${rt.action.params ? JSON.stringify(rt.action.params) : ""}`.trim()],
    ["Próximo disparo", R.nextDueText(rt, now)], ["Último vencimento", rt.last_due_at ? `${dateTimeText(rt.last_due_at)} (${agoText(rt.last_due_at)})` : "nunca"],
    ["Uso de hoje", R.usageText(R.usedToday(runs, rt, now), lim)],
    ["Novas tentativas", rt.max_retries == null ? `padrão global (${settings ? settings.max_retries : "?"})` : String(rt.max_retries)],
    ["Esperas", rt.retry_delays_min ? `${R.retryText(rt.retry_delays_min)} min` : `padrão global (${settings ? R.retryText(settings.retry_delays_min) : "?"} min)`],
    ["Timeout sem batimento", rt.heartbeat_timeout_min == null ? `padrão global (${settings ? settings.heartbeat_timeout_min : "?"} min)` : `${rt.heartbeat_timeout_min} min`],
    ["Falhas seguidas", String(rt.fail_streak || 0)], ["Criada", `${dateTimeText(rt.created_at)} por ${rt.created_by || "?"}`],
  ];
  return h("dl", { class: "app-facts", "data-slot": "facts" }, rows.map(([k, v]) => h("div", { class: "app-row" }, h("dt", { class: "app-sub" }, k), h("dd", null, v))));
}

function detailPage(r, route, ctx) {
  const now = Date.now();
  const back = h("div", { class: "app-row" }, link("#/rotinas", "Voltar para as rotinas", { class: "app-link" }), h("span", { class: "app-grow" }), link("#/rotinas/pipe", "Ver a pipe toda", { class: "app-link" }));
  if (!r.routine.ok) {
    const nf = r.routine.error && r.routine.error.status === 404;
    return [back, nf ? alertBox("warn", "Rotina não encontrada", `Não existe rotina ${route.slug} (ou ela foi apagada; o histórico dela fica na pipe).`) : blockError("Rotina indisponível", r.routine.error)];
  }
  const rt = r.routine.data;
  const runs = okData(r.runs, "runs", []);
  const events = okData(r.events, "events", []);
  const globalRules = okData(r.globalRules, "rules", []);
  const settings = r.settings && r.settings.ok ? r.settings.data : null;
  const st = R.routineState(rt);
  const { access, notice } = accessBlock(r.session);
  const catalog = catalogOf(r.catalog);
  const slot = h("div", { class: "z-stack z-gap-2", "data-slot": "access", role: "status" });
  const block = (n) => slot.replaceChildren(...(n ? [alertBox("warn", n.title, n.text)] : []));
  const off = !access.allowed;

  const act = (label, fn, opts = {}) => button(label, { disabled: off, ...opts, onclick: (e) => withBusy(e.currentTarget, async () => {
    const res = await fn();
    if (!res) return;
    if (res.ok) { ctx.notify("ok", res.title, rt.name); if (res.after) res.after(); else ctx.reload(); return; }
    const n = R.sessionNoticeFor(res);
    if (n) { block(n); return; }
    ctx.notify("fail", "Não deu certo", res.text);
  }) });
  const deps = async () => ({ api: await apiOf({}) });
  const delBtn = act("Apagar", async () => {
    const ok = await confirmDialog({ title: `Apagar a rotina ${rt.name}`, body: "A rotina deixa de disparar e some da lista. O histórico de disparos e a pipe continuam. Apagar não pode ser desfeito pela tela.", confirmLabel: "Apagar", danger: true, typed: rt.name });
    if (!ok) return null;
    return { ...(await R.removeRoutine(rt.id, await deps())), title: "Rotina apagada", after: () => { location.hash = "#/rotinas"; } };
  }, { kind: "danger" });

  const editForm = routineForm({ routine: rt, catalog, disabled: off,
    onSave: async (body, showErrors) => {
      const res = await R.patchRoutine(rt.id, body, { api: await apiOf({}), known: editForm.knownFields() });
      if (res.ok) { ctx.notify("ok", "Rotina salva", rt.name); ctx.reload(); return; }
      const n = R.sessionNoticeFor(res);
      if (n) { block(n); for (const c of editForm.controls) c.setAttribute("disabled", ""); return; }
      showErrors(res.fields, res.text);
    } });

  const openRuns = okData(r.openRuns, "runs", []).filter((x) => ["pendente", "processando", "aguardando"].includes(x.state));
  const mine = openRuns.filter((x) => x.routine_id === rt.id).length;
  const runsById = new Map(runs.map((x) => [x.id, x]));
  const inherited = globalRules.filter((g) => !(rt.rules || []).some((o) => o.kind === g.kind && o.enabled));
  return [
    notice,
    back,
    h("div", { class: "app-row" }, h("h2", { class: "app-mono" }, rt.name), flowState(st.words, st.tone), lastRunStatus(runs[0])),
    h("p", { class: "app-break" }, rt.description || "Resumo a documentar"),
    st.detail ? alertBox(st.tone === "warn" ? "warn" : "info", st.kind === "paused" ? "Rotina pausada" : "Estado", st.detail, { role: "status" }) : null,
    catalogNote(r.catalog),
    panel({ title: "Resumo" }, facts(rt, runs, runs[0], globalRules, settings, now), routineScripts(rt), slot,
      routineActionButtons({ routine: rt, access, ctx, includePause: true }),
      h("div", { class: "app-actions", "data-slot": "actions" }, delBtn)),
    panel({ title: "Editar rotina" }, editForm.el),
    rulesPanel({ title: "Regras de execução", routineId: rt.id, rules: rt.rules || [], catalog, access, ctx,
      note: inherited.length ? `Também valem as globais: ${inherited.map((g) => g.kind).join(", ")}.` : "A regra da rotina substitui a global do mesmo tipo." }),
    panel({ title: "Concorrência e recursos", meta: "padrões globais" },
      settings ? h("ul", { class: "app-items", "data-slot": "concurrency" }, [
        `Esta rotina tem ${mine} disparo(s) em aberto; no total há ${openRuns.length} em aberto (últimos 200 disparos).`,
        `O runner executa até ${settings.max_agent_jobs} job(s) de agente e ${settings.max_script_jobs} script(s) por vez; o resto espera na fila, ninguém é descartado.`,
        `Cada volta do relógio dispara no máximo ${settings.max_fires_per_tick} rotina(s); as demais ficam para o minuto seguinte.`,
        (rt.rules || []).some((x) => x.kind === "uma_por_vez" && x.enabled) ? "Regra \"uma por vez\" ligada: pula se a rotina ainda tem disparo ou job aberto." : "Sem a regra \"uma por vez\": a rotina pode ter vários disparos abertos.",
        (rt.rules || []).concat(globalRules).some((x) => x.kind === "recursos" && x.enabled) ? "Regra \"recursos\" ligada: o portão pula se carga, memória ou disco passarem do limite." : "Sem a regra \"recursos\": o portão não olha carga, memória nem disco.",
      ].map((t) => h("li", null, h("span", { class: "app-sub" }, t)))) : blockError("Padrões indisponíveis", r.settings && r.settings.error)),
    r.runs.ok ? panel({ title: "Disparos", meta: countBadge(runs.length, "neutral") }, runs.length ? h("ul", { class: "app-items", "data-slot": "runs" }, runs.map(runItem)) : empty("Esta rotina ainda não disparou.")) : blockError("Disparos indisponíveis", r.runs.error),
    r.events.ok ? timelinePanel(events, runsById) : blockError("Eventos indisponíveis", r.events.error),
  ];
}

// ---------------------------------------------------------------- pipe

function pipePage(r) {
  if (!r.events.ok) return [blockError("Eventos indisponíveis", r.events.error), guide()];
  const events = r.events.data.events || [];
  const routines = okData(r.routines, "routines", []);
  const names = new Map(routines.map((x) => [x.id, x.name]));
  const nameOf = (id) => names.get(id) || `rotina ${id}`;
  const kinds = [...new Set([...(okData(r.catalog, "event_kinds", [])), ...events.map((e) => e.kind)])].sort();
  const listSlot = h("div", { class: "z-stack z-gap-2", "data-slot": "events" });
  const info = h("span", { class: "app-sub", "aria-live": "polite" });
  const prev = button("Anterior", { onclick: () => { pipeFilter.page -= 1; draw(); } });
  const next = button("Próxima", { onclick: () => { pipeFilter.page += 1; draw(); } });
  const draw = () => {
    const filtered = R.filterEvents(events, pipeFilter);
    const pg = R.paginate(filtered, pipeFilter.page);
    pipeFilter.page = pg.page;
    listSlot.replaceChildren(pg.total ? h("ul", { class: "app-items" }, pg.items.map((e) => eventItem(e, nameOf))) : empty(events.length ? "Nenhum evento com esses filtros." : "Nenhum evento ainda."));
    info.textContent = `${pg.total} evento(s) · página ${pg.page + 1} de ${pg.pages}`;
    prev.disabled = pg.page <= 0;
    next.disabled = pg.page >= pg.pages - 1;
  };
  const sel = (label, key, options) => {
    const s = h("select", { "aria-label": label }, [h("option", { value: "" }, `${label}: todos`), ...options.map(([v, t]) => h("option", { value: v }, t))]);
    s.value = pipeFilter[key];
    s.addEventListener("change", () => { pipeFilter[key] = s.value; pipeFilter.page = 0; draw(); });
    return h("span", { class: "z-input z-select" }, s);
  };
  const filters = h("div", { class: "app-actions", role: "group", "aria-label": "Filtros da pipe" },
    sel("Rotina", "routine", routines.map((x) => [String(x.id), x.name])), sel("Tipo", "kind", kinds.map((k) => [k, R.eventWord(k)])), sel("Severidade", "severity", Object.entries(R.SEVERITY_WORD)));
  draw();
  const ticks = events.filter((e) => e.kind === "tick.slow");
  return [
    !routines.length && r.routines.ok ? alertBox("info", "Nenhuma rotina ainda", "A pipe mostra o que acontece com as rotinas: vencida, portão, job, execução e resultado. Sem rotinas e sem relógio (tick) ligado, ela fica vazia. Crie uma em Rotinas.", { role: "status" }) : null,
    ticks.length ? alertBox("warn", "Relógio lento", `O tick demorou além do limite ${agoText(ticks[0].ts)}: ${ticks[0].message}`) : null,
    panel({ title: "O que está acontecendo", meta: countBadge(events.length, "neutral") }, filters, h("div", { class: "app-row" }, info, h("span", { class: "app-grow" }), prev, next), listSlot,
      h("p", { class: "app-sub" }, "Mostra os últimos 500 eventos de todas as rotinas, do mais novo ao mais velho. Severidade e página são filtradas aqui; só se acrescenta, nada se apaga.")),
    guide(),
  ];
}
