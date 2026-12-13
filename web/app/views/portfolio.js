// Portfólio: list (cards for the active projects + parking-lot table) and the project page (summary + one page per tab).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { alertBox, button, panel, blockError, empty, kv, link, nextId } from "../lib/ui.js";
import { assignDialog } from "../lib/assign-ui.js";
import { agoText, dateTimeText, sizeText, stageLabel } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";
import { status, statusOfLevel, flowState, countBadge } from "../lib/status-ui.js";
import { searchBox, installSlashShortcut, makeViewStore, filterList, queryTokens } from "../lib/smart-search.js";
import { secretsPanel } from "../lib/secrets-view.js";
import { prdTable, prdRows, PRD_RULE } from "../lib/prd-ui.js";
import { newProjectDialog, activateButton, nextStepPanel } from "../lib/project-flow-ui.js";
import { ACTIVE_LIMIT, OPEN, sortActive, sortParking, projectTerms, listCounters, lastCommitAt, summaryCounters } from "../lib/portfolio-view.js";
import { taskRefOf, taskLink } from "../lib/refs.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const STATUS_WORD = { proposta: "proposta", aberta: "aberta", em_andamento: "em andamento", feita: "feita", descartada: "descartada" };
const STATUS_TONE = { proposta: "warn", em_andamento: "active" };
const SIGNAL_LABEL = { deploy: "Deploy", uptime: "Uptime", backup: "Backup", cert: "Certificado", quota: "Cota", "db.health": "Bancos", secrets: "Segredos", commit: "Último commit", next_action: "Próxima ação" };
const STAGES = ["ideia", "prototipo", "mvp", "beta", "producao", "manutencao", "arquivado"];
const TABS = [
  { id: "tarefas", label: "Tarefas" }, { id: "saude", label: "Saúde" }, { id: "bancos", label: "Bancos" }, { id: "segredos", label: "Segredos" },
  { id: "memoria", label: "Memória" }, { id: "prds", label: "PRDs" },
];

const viewStore = makeViewStore("cockpit.portfolio.view", { q: "" });
const store = () => { try { return sessionStorage; } catch (_) { return null; } };import { gitPanel } from "../lib/git-ui.js";
import { askAgent } from "../lib/ask-panel.js";

const enc = encodeURIComponent;
const gitBlock = (r, ctx, projects, only = null) => (r.git && r.git.ok
  ? gitPanel(r.git.data, { api, notify: ctx.notify, reload: ctx.reload, askAgent, only, projects: projects.map((p) => p.slug) }) : null);
const hrefOf = (slug, tab) => `#/portfolio/${enc(slug)}${tab ? `/${tab}` : ""}`;

export default {
  title: "Portfólio",

  load(route) {
    const slug = route.slug;
    const base = { projects: () => api("projects"), agents: () => api("agents") };
    if (!slug) return loadAll({ ...base, folders: () => api("projects/folders"), git: () => api("git") });
    const q = enc(slug);
    switch (route.section) {
      case "tarefas": return loadAll({ ...base, tasks: () => api(`tasks?project=${q}`) });
      case "bancos": return loadAll({ ...base, databases: () => api("databases") });
      case "segredos": return loadAll({ ...base, secrets: () => api(`projects/${q}/secrets`) });
      case "memoria": return loadAll({ ...base, changes: () => api(`projects/${q}/changes?limit=30`) });
      case "prds": return loadAll({ ...base, prds: () => api(`projects/${q}/prds`) });
      case "saude": return loadAll(base);
      default: return loadAll({ ...base, databases: () => api("databases"), tasks: () => api(`tasks?project=${q}`),
        jobs: () => api("jobs?limit=200"), repo: () => api(`projects/${q}/repo`), git: () => api("git") });
    }
  },

  render(r, route, ctx) {
    if (!r.projects.ok) return h("div", { class: "app-screen" }, blockError("Projetos indisponíveis", r.projects.error));
    const projects = r.projects.data.projects || [];
    if (!route.slug) { installSlashShortcut(null); return h("div", { class: "app-screen" }, gitBlock(r, ctx, projects), listView(projects, ctx, activeAgents(r), r.folders && r.folders.ok ? r.folders.data : {})); }
    installSlashShortcut(null);
    const project = projects.find((p) => p.slug === route.slug);
    if (!project) return h("div", { class: "app-screen" }, link("#/portfolio", "Voltar para os projetos", { class: "app-back" }),
      alertBox("warn", "Projeto não encontrado", `Não há projeto com o nome "${route.slug}" (arquivados não aparecem aqui).`),
      h("p", null, link("#/portfolio", "Ver a lista de projetos", { class: "app-link" })));
    if (route.section) return h("div", { class: "app-screen" }, tabPage(project, route.section, r));
    return h("div", { class: "app-screen" }, summaryView(project, r, ctx), gitBlock(r, ctx, projects, project.slug));
  },
};

// ---------------------------------------------------------------- list

const statNum = (label, value, sub, tone) => h("div", { class: "app-stat", "data-tone": tone || undefined },
  h("span", { class: "app-stat__label" }, label), h("strong", { class: "app-stat__value app-num" }, String(value)), sub ? h("span", { class: "app-stat__sub" }, sub) : null);

function healthStatus(p) {
  const reason = (p.rag_detail && p.rag_detail.reason) || "";
  const el = status({ kind: statusOfLevel(p.rag), showAge: false });
  if (reason) { el.setAttribute("title", reason); }
  return el;
}

const activeAgents = (r) => (r.agents && r.agents.ok ? r.agents.data.agents || [] : []);

function projectCard(p, ctx, agents) {
  const commit = lastCommitAt(p);
  return h("article", { class: "z-panel app-card", "data-slug": p.slug },
    h("div", { class: "app-row" }, h("h3", { class: "app-grow" }, link(hrefOf(p.slug), p.name || p.slug, { class: "app-link" })), healthStatus(p)),
    h("p", null, p.next_action ? p.next_action : h("span", { class: "app-sub" }, "sem próxima ação")),
    h("p", { class: "app-sub" }, `${stageLabel(p.stage)} · último commit ${commit ? agoText(commit) : "sem dado"}`),
    h("div", { "data-slot": "assign" }, button("Atribuir tarefa", { onclick: () => assignDialog(ctx, { project: p.slug, agents }) })));
}

function listView(projects, ctx, agents, folderInfo = {}) {
  const c = listCounters(projects);
  const active = sortActive(projects);
  const parking = sortParking(projects);
  const view = viewStore.load(store());
  const wrap = h("div", { class: "z-stack z-gap-3" });
  let input = null;
  const draw = () => {
    const rows = filterList(parking, view.q, projectTerms);
    const filtered = queryTokens(view.q).length > 0;
    const count = h("span", { class: "app-sub", role: "status" }, filtered ? `${rows.length} de ${parking.length}` : `${parking.length} projeto${parking.length === 1 ? "" : "s"}`);
    const body = rows.length ? h("div", { class: "z-table__scroll", role: "region", "aria-label": "Projetos no parking lot", tabindex: "0" },
      h("table", { class: "z-table" },
        h("thead", null, h("tr", null, ["Projeto", "Estágio", "Próxima ação", "Saúde", ""].map((t) => h("th", { scope: "col" }, t)))),
        h("tbody", null, rows.map((p) => h("tr", null,
          h("td", null, link(hrefOf(p.slug), p.name || p.slug, { class: "app-link" })),
          h("td", null, stageLabel(p.stage)),
          h("td", null, p.next_action ? h("span", { class: "app-clamp" }, p.next_action) : h("span", { class: "app-sub" }, "sem próxima ação")),
          h("td", null, healthStatus(p)),
          h("td", null, activateButton(ctx, p, projects)))))))
      : h("div", { class: "z-stack z-gap-2" }, empty(filtered ? "Nenhum projeto combina com a busca." : "Nenhum projeto no parking lot."),
        filtered ? h("button", { type: "button", class: "z-btn z-btn--sm", onclick: () => { view.q = ""; viewStore.save(store(), view); if (input) input.value = ""; draw(); } }, "Limpar filtros") : null);
    wrap.replaceChildren(count, body);
  };
  input = searchBox({ id: "portfolio-search", value: view.q, placeholder: "Buscar projeto (nome, estágio, saúde)", onInput: (v) => { view.q = v; viewStore.save(store(), view); draw(); } });
  input.setAttribute("aria-label", "Buscar projeto");
  installSlashShortcut(() => input);
  draw();
  return h("div", { class: "app-screen" },
    h("div", { class: "app-head" }, h("h2", { class: "app-grow" }, "Projetos"),
      button("Novo projeto", { kind: "primary", small: false, onclick: () => newProjectDialog(ctx, { projects, folders: folderInfo.folders || [], registered: folderInfo.registered || [], base: folderInfo.base }) })),
    h("div", { class: "app-stats" },
      statNum("Ativos", c.active, c.overLimit ? `acima da regra: no máximo ${ACTIVE_LIMIT}` : `regra: no máximo ${ACTIVE_LIMIT}`, c.overLimit ? "warn" : null),
      statNum("Parking lot", c.parking),
      statNum("Com alerta", c.withAlert, "saúde amarela ou vermelha", c.withAlert ? "warn" : null),
      statNum("Sem dado", c.noData, "saúde desconhecida")),
    h("section", { class: "z-stack z-gap-2", "aria-labelledby": "pf-active" },
      h("h3", { id: "pf-active" }, "Ativos ", countBadge(c.overLimit ? c.active : 0)),
      active.length ? h("div", { class: "app-grid-cards" }, active.map((p) => projectCard(p, ctx, agents))) : empty("Nenhum projeto ativo.")),
    h("section", { class: "z-stack z-gap-2", "aria-labelledby": "pf-parking" },
      h("h3", { id: "pf-parking" }, "Parking lot"),
      h("span", { class: "z-input" }, input),
      wrap));
}

// ---------------------------------------------------------------- project summary

function counterLink(label, value, href, tone) {
  return h("a", { class: "app-stat", href, "data-tone": tone || undefined },
    h("span", { class: "app-stat__label" }, label), h("strong", { class: "app-stat__value app-num" }, value === null ? "sem dado" : String(value)));
}

function summaryView(p, r, ctx) {
  const dbs = r.databases && r.databases.ok ? (r.databases.data.databases || []).filter((d) => d.project === p.slug) : null;
  const tasks = r.tasks && r.tasks.ok ? r.tasks.data.tasks || [] : null;
  const n = summaryCounters({ tasks, databases: dbs });
  return h("div", { class: "app-screen" },
    link("#/portfolio", "Voltar para os projetos", { class: "app-back" }),
    h("div", { class: "app-head" }, h("h2", { tabindex: "-1" }, p.name || p.slug), healthStatus(p),
      h("span", { class: "app-sub app-grow" }, `${p.is_active ? "ativo" : "parking lot"} · ${stageLabel(p.stage)}`)),
    h("p", { class: "app-sub" }, (p.rag_detail && p.rag_detail.reason) || "sem motivo informado"),
    h("div", { class: "app-stats" },
      counterLink("Tarefas abertas", n.openTasks, hrefOf(p.slug, "tarefas")),
      counterLink("Propostas", n.proposals, hrefOf(p.slug, "tarefas"), n.proposals ? "warn" : null),
      counterLink("Bancos com problema", n.dbProblems, hrefOf(p.slug, "bancos"), n.dbProblems ? "warn" : null),
      counterLink("PRDs", "ver", hrefOf(p.slug, "prds")),
      counterLink("Mudanças recentes", "ver", hrefOf(p.slug, "memoria"))),
    !r.tasks.ok ? blockError("Tarefas indisponíveis", r.tasks.error) : null,
    !r.databases.ok ? blockError("Bancos indisponíveis", r.databases.error) : null,
    tasks ? nextStepPanel(ctx, p, { tasks, jobs: r.jobs && r.jobs.ok ? r.jobs.data.jobs || [] : [], repo: r.repo && r.repo.ok ? r.repo.data : null }) : null,
    h("div", { "data-slot": "assign" }, button("Atribuir tarefa", { onclick: () => assignDialog(ctx, { project: p.slug, tasks, agents: activeAgents(r) }) })),
    nextActionPanel(p, r, ctx),
    tabBar(p.slug, null));
}

function tabBar(slug, active) {
  return h("nav", { class: "app-tabs", "aria-label": "Abas do projeto" },
    [{ id: null, label: "Resumo" }, ...TABS].map((t) => h("a", { class: "app-tab", href: hrefOf(slug, t.id), "aria-current": (t.id || null) === (active || null) ? "page" : null }, t.label)));
}

// ---------------------------------------------------------------- tabs

function tabPage(p, tab, r) {
  const label = (TABS.find((t) => t.id === tab) || {}).label || tab;
  let body;
  if (tab === "tarefas") body = tasksPanel(r.tasks, p);
  else if (tab === "saude") body = ragPanel(p);
  else if (tab === "bancos") body = databasesPanel(r.databases, p);
  else if (tab === "segredos") body = secretsPanel(r.secrets, p.slug, { api });
  else if (tab === "memoria") body = memoryPanel(r.changes, p.slug);
  else body = prdsPanel(r.prds, p.slug);
  return h("div", { class: "app-screen" },
    link(hrefOf(p.slug), "Voltar para o projeto", { class: "app-back" }),
    h("div", { class: "app-head" }, h("h2", { tabindex: "-1" }, `${p.name || p.slug}: ${label}`)),
    tabBar(p.slug, tab), body);
}

function nextActionPanel(p, r, ctx) {
  const id = nextId("next");
  const status = h("div", { class: "z-stack z-gap-2", role: "status" });
  let timer = null;
  const flash = (text) => { // "salvo" is plain text in the status region and goes away after 3 s
    status.replaceChildren(h("span", { class: "app-sub" }, text));
    clearTimeout(timer);
    timer = setTimeout(() => status.replaceChildren(), 3000);
  };
  const input = h("input", { id, type: "text", value: p.next_action || "", maxlength: "500", placeholder: "O que fazer agora neste projeto?", "aria-describedby": `${id}-hint` });
  input.value = p.next_action || "";
  let saved = p.next_action || "";
  const save = async () => {
    const value = input.value.trim();
    if (value === saved.trim()) return;
    status.replaceChildren();
    input.setAttribute("aria-busy", "true");
    try {
      await api(`projects/${encodeURIComponent(p.slug)}`, { method: "PATCH", body: { next_action: value === "" ? null : value } });
      saved = value;
      flash("salvo");
      ctx.reload();
    } catch (err) {
      input.setAttribute("aria-invalid", "true");
      status.replaceChildren(alertBox("fail", "Não salvou a próxima ação", errorMessage(err)));
    } finally {
      input.removeAttribute("aria-busy");
    }
  };
  input.addEventListener("input", () => input.removeAttribute("aria-invalid"));
  input.addEventListener("change", save); // fires when the field is left (or Enter) with a changed value
  input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } });

  const toggleId = nextId("active");
  const toggle = h("input", { id: toggleId, type: "checkbox", role: "switch" });
  toggle.checked = !!p.is_active;
  toggle.addEventListener("change", async () => {
    const want = toggle.checked;
    toggle.disabled = true;
    status.replaceChildren();
    try {
      const res = await api(`projects/${encodeURIComponent(p.slug)}`, { method: "PATCH", body: { is_active: want } });
      for (const w of (res && res.warnings) || []) ctx.notify("warn", "Aviso", w);
      ctx.reload();
    } catch (err) {
      toggle.checked = !want;
      status.replaceChildren(alertBox("fail", "Não mudou o estado do projeto", errorMessage(err)));
    } finally {
      toggle.disabled = false;
    }
  });

  const stageId = nextId("stage");
  const stageSel = h("select", { id: stageId, onchange: async (e) => {
    const want = e.target.value;
    e.target.disabled = true;
    status.replaceChildren();
    try { await api(`projects/${encodeURIComponent(p.slug)}`, { method: "PATCH", body: { stage: want } }); ctx.reload(); }
    catch (err) { e.target.value = p.stage; status.replaceChildren(alertBox("fail", "Não mudou o estágio", errorMessage(err))); }
    finally { e.target.disabled = false; }
  } }, STAGES.map((s) => h("option", { value: s }, stageLabel(s))));
  stageSel.value = p.stage;

  return panel({ title: "Próxima ação", meta: p.next_action_at ? `definida ${agoText(p.next_action_at)}` : null },
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: id }, "Próxima ação (salva ao sair do campo)"), h("span", { class: "z-input" }, input),
      h("span", { class: "z-field__hint", id: `${id}-hint` }, "Escreva uma frase curta. Enter ou sair do campo salva; campo vazio limpa.")),
    h("label", { class: "z-switch", for: toggleId }, toggle, h("span", null, "Projeto ativo (conta na regra dos 3)")),
    h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: stageId }, "Estágio"), h("span", { class: "z-input z-select" }, stageSel)),
    status,
    kv([
      ["Categoria", p.category || "sem dado"],
      ["Revisão", p.review_at ? dateTimeText(p.review_at) : "sem data"],
      ["Atualizado", agoText(p.updated_at)],
    ]));
}


function ragPanel(p) {
  const d = p.rag_detail || {};
  const axis = (name, ax) => {
    const signals = ax && ax.signals ? Object.entries(ax.signals) : [];
    return h("div", { class: "z-stack z-gap-2" },
      h("div", { class: "app-row" }, h("strong", null, name), status({ kind: statusOfLevel(ax && ax.level), showAge: false })),
      signals.length ? h("dl", { class: "app-signals" }, signals.flatMap(([k, s]) => [
        h("dt", null, SIGNAL_LABEL[k] || k, " ", status({ kind: statusOfLevel(s.level), showAge: false })), h("dd", null, s.reason || ""),
      ])) : h("p", { class: "app-sub" }, "nenhum sinal com dado"));
  };
  return panel({ title: "Saúde (RAG)", meta: healthStatus(p) },
    h("p", { class: "app-sub" }, d.reason || "sem motivo informado"),
    axis("Operação", d.operation), axis("Momentum", d.momentum),
    d.unknown && d.unknown.length ? h("p", { class: "app-sub" }, `Sem dado: ${d.unknown.map((u) => (u && u.signal ? SIGNAL_LABEL[u.signal] || u.signal : u)).join(", ")}`) : null,
    d.disabled && d.disabled.length ? h("p", { class: "app-sub" }, `Desligados nas faixas: ${d.disabled.join(", ")}`) : null);
}

function databasesPanel(res, p) {
  if (!res.ok) return panel({ title: "Bancos" }, blockError("Bancos indisponíveis", res.error));
  const dbs = (res.data.databases || []).filter((d) => d.project === p.slug);
  return panel({ title: "Bancos", meta: String(dbs.length) },
    dbs.length ? h("ul", { class: "app-items" }, dbs.map((d) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, d.label || `banco ${d.id}`), status({ kind: statusOfLevel(d.level), showAge: false })),
      h("span", { class: "app-sub" }, `${d.stats ? sizeText(d.stats.total_bytes) : "tamanho sem dado"} · ${d.reason || ""}`)))) : empty("Nenhum banco registrado para este projeto."));
}

function tasksPanel(res, p) {
  if (!res.ok) return panel({ title: "Tarefas abertas" }, blockError("Tarefas indisponíveis", res.error));
  const tasks = (res.data.tasks || []).filter((t) => OPEN.has(t.status));
  return panel({ title: "Tarefas abertas", meta: String(tasks.length) },
    tasks.length ? h("ul", { class: "app-items" }, tasks.map((t) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, taskLink(taskRefOf(t)), ` · ${t.title}`), flowState(STATUS_WORD[t.status] || t.status, STATUS_TONE[t.status])),
      t.priority ? h("span", { class: "app-sub" }, `prioridade ${t.priority}`) : null))) : empty("Nenhuma tarefa aberta."),
    h("p", { class: "app-sub" }, link("#/tarefas", "Abrir a tela de tarefas", { class: "app-link" })));
}

function memoryPanel(res, slug) {
  if (!res.ok) return panel({ title: "Memória de mudanças" }, blockError("Memória indisponível", res.error));
  const c = res.data;
  const summaries = c.summaries || [];
  const changes = c.changes || [];
  const item = (x) => h("details", { class: "z-panel z-accordion__item" },
    h("summary", { class: "z-accordion__head" }, `${dateTimeText(x.occurred_at)} · ${x.env}/${x.kind}${x.ref ? ` · ${x.ref}` : ""}`),
    h("div", { class: "z-accordion__body z-stack z-gap-2" },
      h("p", { class: "app-change" }, x.what_changed),
      x.why ? h("p", { class: "app-sub" }, `Por quê: ${x.why}`) : null,
      x.verification ? h("p", { class: "app-sub" }, `Verificação: ${x.verification}`) : null,
      x.pending ? h("p", { class: "app-sub" }, `Pendente: ${x.pending}`) : null,
      x.files && x.files.length ? h("p", { class: "app-sub app-mono" }, x.files.join(", ")) : null,
      h("p", { class: "app-sub" }, `registrado por ${x.actor || "?"}`)));
  return panel({ title: "Memória de mudanças", meta: `${c.full_count ?? changes.length} de ${c.full_limit ?? 30} completos` },
    c.needs_summary ? alertBox("warn", "Falta resumir", "Há registros além dos 30 mais recentes sem resumo.") : null,
    summaries.length ? h("div", { class: "z-stack z-gap-2" }, h("strong", null, "Resumos"),
      summaries.map((s) => h("div", { class: "z-stack z-gap-1" }, h("span", { class: "app-sub" }, `${dateTimeText(s.covers_from)} a ${dateTimeText(s.covers_to)} · ${s.covers_count} registros`), h("p", { class: "app-change" }, s.body)))) : null,
    changes.length ? h("div", { class: "z-accordion", "data-z": "accordion" }, changes.map(item)) : empty("Nenhuma mudança registrada."),
    h("p", { class: "app-sub" }, link(`#/memoria/${encodeURIComponent(slug)}`, "Registrar mudança", { class: "app-link" })));
}

function prdsPanel(res, slug) {
  if (!res.ok) return panel({ title: "PRDs" }, blockError("PRDs indisponíveis", res.error));
  const prds = prdRows(res.data);
  return panel({ title: "PRDs do projeto", meta: String(prds.length) },
    prdTable(prds, slug, { compact: true }),
    h("p", { class: "app-sub" }, PRD_RULE, " ", link(`#/prds/${encodeURIComponent(slug)}`, "Ver a lista completa", { class: "app-link" })));
}

