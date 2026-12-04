// Portfólio: table of all projects and, with #/portfolio/<slug>, the project detail with inline edits.
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { alertBox, panel, chip, levelChip, ageBadge, blockError, empty, kv, link, dataTable, nextId } from "../lib/ui.js";
import { agoText, dateTimeText, sizeText, stageLabel } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

const OPEN = new Set(["proposta", "aberta", "em_andamento"]);
const STATUS_WORD = { proposta: "proposta", aberta: "aberta", em_andamento: "em andamento", feita: "feita", descartada: "descartada" };
const SIGNAL_LABEL = { deploy: "Deploy", uptime: "Uptime", backup: "Backup", cert: "Certificado", quota: "Cota", "db.health": "Bancos", secrets: "Segredos", commit: "Último commit", next_action: "Próxima ação" };
const STAGES = ["ideia", "prototipo", "mvp", "beta", "producao", "manutencao", "arquivado"];
const rank = { red: 3, yellow: 2, green: 1, unknown: 0 };

export default {
  title: "Portfólio",

  load(route) {
    const slug = route.slug;
    const base = { projects: () => api("projects") };
    if (!slug) return loadAll(base);
    const q = encodeURIComponent(slug);
    return loadAll({
      ...base,
      databases: () => api("databases"),
      tasks: () => api(`tasks?project=${q}`),
      changes: () => api(`projects/${q}/changes?limit=30`),
      docs: () => api(`projects/${q}/docs?status=vigente`),
      context: () => api(`agent/context?project=${q}`),
    });
  },

  render(r, route, ctx) {
    if (!r.projects.ok) return h("div", { class: "app-screen" }, blockError("Projetos indisponíveis", r.projects.error));
    const projects = r.projects.data.projects || [];
    if (!route.slug) return h("div", { class: "app-screen" }, listView(projects, r.projects.data.sampled_at));
    const project = projects.find((p) => p.slug === route.slug);
    if (!project) return h("div", { class: "app-screen" }, backLink(),
      alertBox("warn", "Projeto não encontrado", `Não há projeto com o nome "${route.slug}" (arquivados não aparecem aqui).`));
    return h("div", { class: "app-screen" }, backLink(), detailView(project, r, ctx));
  },
};

const backLink = () => h("p", { class: "app-sub" }, link("#/portfolio", "← Todos os projetos", { class: "app-link" }));

// ---------------------------------------------------------------- list

function listView(projects, sampledAt) {
  const rows = [...projects].sort((a, b) => Number(b.is_active) - Number(a.is_active) || rank[b.rag] - rank[a.rag] || a.slug.localeCompare(b.slug));
  const active = projects.filter((p) => p.is_active).length;
  const table = dataTable({
    title: "Projetos", label: "Tabela de projetos", searchLabel: "Buscar projeto", keep: "portfolio-search", pageSize: 10, rows,
    columns: [
      { label: "Projeto", value: (p) => p.slug, cell: (p) => link(`#/portfolio/${encodeURIComponent(p.slug)}`, p.name || p.slug, { class: "app-link" }) },
      { label: "Estágio", value: (p) => p.stage || "", cell: (p) => chip("neutral", stageLabel(p.stage)) },
      { label: "Situação", value: (p) => (p.is_active ? 0 : 1), cell: (p) => (p.is_active ? chip("active", "ativo") : chip("neutral", "parking lot")) },
      { label: "Próxima ação", value: (p) => p.next_action || "", cell: (p) => (p.next_action ? h("span", { class: "app-clamp" }, p.next_action) : h("span", { class: "app-sub" }, "sem próxima ação")) },
      { label: "Saúde", value: (p) => rank[p.rag] ?? 0, cell: (p) => h("div", { class: "app-stack-tight" }, levelChip(p.rag), h("span", { class: "app-sub" }, (p.rag_detail && p.rag_detail.reason) || "")) },
    ],
  });
  return h("div", { class: "app-screen" },
    h("div", { class: "app-head" }, h("h2", null, "Projetos"), chip(active > 3 ? "warn" : "info", `${active} ativo${active === 1 ? "" : "s"} (regra: no máximo 3)`), h("span", { class: "app-grow" }), ageBadge({ at: sampledAt })),
    table);
}

// ---------------------------------------------------------------- detail

function detailView(p, r, ctx) {
  const dbs = r.databases.ok ? (r.databases.data.databases || []).filter((d) => d.project === p.slug) : null;
  const tasks = r.tasks.ok ? (r.tasks.data.tasks || []).filter((t) => OPEN.has(t.status)) : null;
  return h("div", { class: "app-screen" },
    h("div", { class: "app-head" }, h("h2", null, p.name || p.slug), chip(p.is_active ? "active" : "neutral", p.is_active ? "ativo" : "parking lot"), chip("neutral", stageLabel(p.stage)), levelChip(p.rag), h("span", { class: "app-grow" })),
    h("div", { class: "app-cols app-cols--wide" },
      h("div", { class: "z-stack z-gap-5" }, nextActionPanel(p, r, ctx), ragPanel(p)),
      h("div", { class: "z-stack z-gap-5" }, databasesPanel(r, dbs), tasksPanel(r, tasks))),
    h("div", { class: "app-cols app-cols--wide" }, memoryPanel(r, p.slug), docsPanel(r, p.slug)));
}

function nextActionPanel(p, r, ctx) {
  const id = nextId("next");
  const status = h("div", { class: "z-stack z-gap-2", role: "status" });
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
      status.replaceChildren(chip("ok", "salvo"));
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

  const a = r.context.ok ? r.context.data.access || {} : null;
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
      a ? ["Caminho", h("span", { class: "app-mono" }, a.local_path || "sem dado")] : null,
      a ? ["Remote", h("span", { class: "app-mono" }, a.git_remote || "sem remote")] : null,
    ]),
    !r.context.ok ? h("p", { class: "app-sub" }, "Contexto do agente indisponível: sem caminho e remote.") : null);
}

function ragPanel(p) {
  const d = p.rag_detail || {};
  const axis = (name, ax) => {
    const signals = ax && ax.signals ? Object.entries(ax.signals) : [];
    return h("div", { class: "z-stack z-gap-2" },
      h("div", { class: "app-row" }, h("strong", null, name), levelChip(ax && ax.level)),
      signals.length ? h("dl", { class: "app-signals" }, signals.flatMap(([k, s]) => [
        h("dt", null, SIGNAL_LABEL[k] || k, " ", levelChip(s.level)), h("dd", null, s.reason || ""),
      ])) : h("p", { class: "app-sub" }, "nenhum sinal com dado"));
  };
  return panel({ title: "Saúde (RAG)", meta: levelChip(p.rag) },
    h("p", { class: "app-sub" }, d.reason || "sem motivo informado"),
    axis("Operação", d.operation), axis("Momentum", d.momentum),
    d.unknown && d.unknown.length ? h("p", { class: "app-sub" }, `Sem dado: ${d.unknown.join(", ")}`) : null,
    d.disabled && d.disabled.length ? h("p", { class: "app-sub" }, `Desligados nas faixas: ${d.disabled.join(", ")}`) : null);
}

function databasesPanel(r, dbs) {
  if (!r.databases.ok) return panel({ title: "Bancos" }, blockError("Bancos indisponíveis", r.databases.error));
  return panel({ title: "Bancos", meta: String(dbs.length) },
    dbs.length ? h("ul", { class: "app-items" }, dbs.map((d) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, d.label || `banco ${d.id}`), levelChip(d.level)),
      h("span", { class: "app-sub" }, `${d.stats ? sizeText(d.stats.total_bytes) : "tamanho sem dado"} · ${d.reason || ""}`)))) : empty("Nenhum banco registrado para este projeto."));
}

function tasksPanel(r, tasks) {
  if (!r.tasks.ok) return panel({ title: "Tarefas abertas" }, blockError("Tarefas indisponíveis", r.tasks.error));
  return panel({ title: "Tarefas abertas", meta: String(tasks.length) },
    tasks.length ? h("ul", { class: "app-items" }, tasks.map((t) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, `${t.code} · ${t.title}`), chip(t.status === "proposta" ? "info" : t.status === "em_andamento" ? "active" : "neutral", STATUS_WORD[t.status] || t.status)),
      t.priority ? h("span", { class: "app-sub" }, `prioridade ${t.priority}`) : null))) : empty("Nenhuma tarefa aberta."));
}

function memoryPanel(r, slug) {
  if (!r.changes.ok) return panel({ title: "Memória de mudanças" }, blockError("Memória indisponível", r.changes.error));
  const c = r.changes.data;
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

function docsPanel(r, slug) {
  if (!r.docs.ok) return panel({ title: "PRDs vigentes" }, blockError("Documentos indisponíveis", r.docs.error));
  const docs = r.docs.data.docs || r.docs.data.versions || (Array.isArray(r.docs.data) ? r.docs.data : []);
  return panel({ title: "PRDs e especificações vigentes", meta: String(docs.length) },
    docs.length ? h("ul", { class: "app-items" }, docs.map((d) => h("li", null,
      h("div", { class: "app-row" }, h("span", { class: "app-grow app-break" }, d.title), chip("info", d.kind || "doc"), chip("ok", `v${d.version}`), chip("neutral", d.status || "")),
      h("span", { class: "app-sub" }, `criado ${agoText(d.created_at)} por ${d.created_by || "?"}`)))) : empty("Nenhum PRD ou especificação vigente."),
    h("p", { class: "app-sub" }, link(`#/prds/${encodeURIComponent(slug)}`, "Gerir versões", { class: "app-link" })));
}

