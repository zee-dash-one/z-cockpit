// Bancos: registry of databases. Register, request a check, remove from the registry (the file is never touched).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { blockError, dataTable, button, alertBox, confirmDialog, fullScreenModal } from "../lib/ui.js";
import { searchBox } from "../lib/smart-search.js";
import { status, statusOfLevel, flowState } from "../lib/status-ui.js";
import { runForm, doWrite } from "../lib/crud.js";
import { validateDatabase, databaseBody, DB_ENGINE, DB_SCOPE, DB_ROLE } from "../lib/forms.js";
import { sizeText, levelInfo } from "../lib/format.js";
import { REFRESH } from "../lib/config.js";

export const refresh = { intervalMs: REFRESH.slowMs };

export default {
  title: "Bancos",
  load() { return loadAll({ databases: () => api("databases"), projects: () => api("projects") }); },

  render(r, route, ctx) {
    if (!r.databases.ok) return h("div", { class: "app-screen" }, blockError("Bancos indisponíveis", r.databases.error));
    const dbs = r.databases.data.databases || [];
    const slugs = r.projects.ok ? r.projects.data.projects.map((p) => p.slug).sort() : [];
    return h("div", { class: "app-screen" },
      h("div", { class: "app-toolbar" }, h("span", { class: "app-grow" }), r.databases.data.sampled_at ? status({ kind: "ok", at: r.databases.data.sampled_at, live: true }) : null,
        button("Registrar banco", { kind: "primary", small: false, onclick: () => register(ctx, slugs) })),
      alertBox("info", "Remover do registro não toca no arquivo", "O banco continua no disco; só deixa de ser monitorado. Só o dono (sessão humana) registra e remove."),
      dataTable({
        title: "Bancos registrados", label: "Bancos registrados", searchLabel: "Buscar banco", keep: "dbs-admin", rows: dbs, pageSize: 10, emptyText: "Nenhum banco registrado.",
        columns: [
          { label: "Banco", value: (d) => d.label || "", cell: (d) => h("div", { class: "app-stack-tight" },
            d.engine === "sqlite"
              ? h("button", { type: "button", class: "z-btn z-btn--sm", style: "align-self:flex-start", onclick: () => openDbReader(ctx, d) }, d.label || `banco ${d.id}`)
              : h("span", { class: "app-break" }, d.label || `banco ${d.id}`),
            h("span", { class: "app-sub" }, `${d.engine} · ${d.scope}${d.role ? ` · ${d.role}` : ""}${d.critical ? " · crítico" : ""}`), d.path ? h("span", { class: "app-sub app-mono" }, d.path) : null) },
          { label: "Projeto", value: (d) => d.project || "", cell: (d) => d.project || "sem projeto" },
          { label: "Sinal", value: (d) => levelInfo(d.level).word, cell: (d) => sinal(d) },
          { label: "Observação", value: (d) => sinais(d).map((s) => s.text).join(" · "), cell: (d) => observacao(d) },
          { label: "Tamanho", num: true, value: (d) => (d.stats && d.stats.total_bytes) ?? -1, cell: (d) => (d.stats ? sizeText(d.stats.total_bytes) : "sem dado") },
          { label: "Ações", sort: false, cell: (d) => h("div", { class: "app-actions" },
            d.engine === "sqlite" ? button("Pedir check", { onclick: (e) => doWrite(ctx, e.currentTarget, async () => { const res = await api(`databases/${d.id}/check`, { method: "POST" }); if (res && res.deduped) ctx.notify("info", "Já havia um pedido", "O próximo ciclo do coletor faz o check."); }, "Check pedido", `${d.label || d.id}: o coletor mede no próximo ciclo.`) }) : null,
            button("Remover", { kind: "danger", onclick: () => remove(ctx, d) })) },
        ],
      }));
  },
};

// Um estado só (ícone + cor + palavra); o motivo vai no title.
function sinal(d) {
  const el = status({ kind: statusOfLevel(d.level), showAge: false });
  if (d.reason) el.setAttribute("title", d.reason);
  return el;
}

function sinais(d) {
  const out = [];
  if (d.stats && d.stats.total_bytes === 0) out.push({ text: "vazio: candidato a limpeza", warn: true });
  if (/só metadados/.test(d.reason || "")) out.push({ text: "só metadados" });
  if (d.monitored === false) out.push({ text: "não monitorado" });
  return out;
}

// Texto só; ícone de aviso apenas para "vazio".
function observacao(d) {
  const parts = sinais(d).map((s) => (s.warn ? flowState(s.text, "warn") : s.text));
  return parts.length ? h("span", { class: "app-sub" }, parts.flatMap((x, i) => (i ? [" · ", x] : [x]))) : null;
}

const opt = (list, empty) => [...(empty ? [{ value: "", label: empty }] : []), ...list.map((v) => ({ value: v, label: v }))];

function register(ctx, slugs) {
  return runForm(ctx, {
    title: "Registrar banco", intro: "Só leitura: o cockpit nunca escreve no banco registrado.", submitLabel: "Registrar",
    values: { engine: "sqlite", scope: "local", monitor: "full" },
    fields: [
      { name: "engine", label: "Motor", type: "select", options: opt(DB_ENGINE) },
      { name: "path", label: "Caminho absoluto do arquivo", type: "text", maxlength: 1024, placeholder: "/data/git/z-one/app/.data/app.sqlite", show: (v) => v.engine === "sqlite" },
      { name: "label", label: "Nome (opcional para SQLite; obrigatório nos outros motores)", type: "text", maxlength: 80 },
      { name: "project", label: "Projeto", type: "select", options: opt(slugs, "sem projeto") },
      { name: "scope", label: "Ambiente", type: "select", options: opt(DB_SCOPE) },
      { name: "role", label: "Papel", type: "select", options: opt(DB_ROLE, "sem papel") },
      { name: "monitor", label: "Modo de monitoramento", type: "select", options: [{ value: "full", label: "completo (abre o arquivo e roda quick_check)" }, { value: "metadata", label: "só metadados (nunca abre o arquivo)" }], show: (v) => v.engine === "sqlite" },
      { name: "budget_mb", label: "Orçamento de tamanho (MB, opcional)", type: "number", placeholder: "500" },
      { name: "critical", label: "Banco crítico (vermelho vira alerta no Hoje)", type: "checkbox" },
    ],
    validate: validateDatabase,
    onSubmit: (v) => api("databases", { method: "POST", body: databaseBody(v) }),
  }, "Banco registrado", (d) => d.label || `#${d.id}`);
}

async function remove(ctx, d) {
  const name = d.label || String(d.id);
  const ok = await confirmDialog({ title: "Remover do registro?", body: `"${name}" deixa de ser monitorado e perde o histórico de medidas. O arquivo no disco não é tocado.`, confirmLabel: "Remover do registro", danger: true, typed: name });
  if (!ok) return;
  try {
    await api(`databases/${d.id}`, { method: "DELETE" });
    ctx.notify("ok", "Removido do registro", name);
    ctx.reload();
  } catch (err) {
    ctx.notify("fail", "Não removeu", errorMessage(err));
  }
}

function shortVal(v) {
  if (v === null || v === undefined) return "—";
  const s = typeof v === "string" ? v : JSON.stringify(v);
  return s.length > 48 ? `${s.slice(0, 45)}...` : s;
}

function openRowModal(tableName, row) {
  const items = Object.entries(row).map(([k, v]) =>
    h("div", { class: "z-stack z-gap-1", style: "padding: var(--z-space-2) 0; border-bottom: 1px solid var(--z-line);" },
      h("span", { class: "app-sub app-mono" }, k),
      h("pre", { class: "app-change", style: "margin:0; white-space: pre-wrap; word-break: break-word;" }, v === null || v === undefined ? "null" : String(v))));
  fullScreenModal({ title: `${tableName}`, subtitle: "Registro completo (somente leitura)", body: h("div", { class: "z-stack z-gap-2" }, ...items) });
}

async function openDbReader(ctx, d) {
  const body = h("div", { class: "z-stack z-gap-3" }, h("p", { class: "app-sub" }, "Carregando tabelas..."));
  fullScreenModal({ title: d.label || `Banco #${d.id}`, subtitle: `${d.engine} · ${d.path || ""}`, body });
  try {
    const res = await api(`databases/${d.id}/tables`);
    const tables = res.tables || [];
    if (!tables.length) {
      body.replaceChildren(alertBox("info", "Sem tabelas", "Este banco não possui tabelas de usuário."));
      return;
    }
    let activeTable = tables[0];
    let filterText = "";
    let currentData = { columns: [], rows: [] };
    const tabs = h("div", { class: "z-cluster z-gap-2" });
    const tableSlot = h("div", { class: "z-stack z-gap-2" });
    const filter = searchBox({ id: `db-filter-${d.id}`, value: "", placeholder: "Filtrar registros...", onInput: (q) => { filterText = q.toLowerCase(); renderRows(); } });

    const renderRows = () => {
      const cols = currentData.columns || [];
      const rows = (currentData.rows || []).filter((r) => !filterText || cols.some((c) => String(r[c] ?? "").toLowerCase().includes(filterText)));
      if (!rows.length) {
        tableSlot.replaceChildren(h("p", { class: "app-sub" }, "Nenhum registro encontrado."));
        return;
      }
      const tbl = h("table", { class: "z-table" },
        h("thead", null, h("tr", null, ...cols.map((c) => h("th", null, c)))),
        h("tbody", null, ...rows.map((r) => h("tr", { style: "cursor:pointer", onclick: () => openRowModal(activeTable, r) },
          ...cols.map((c) => h("td", { title: r[c] == null ? "" : String(r[c]) }, shortVal(r[c])))))));
      tableSlot.replaceChildren(h("div", { class: "z-table-wrap" }, tbl));
    };

    const loadTable = async (name) => {
      activeTable = name;
      for (const b of tabs.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.dataset.table === name));
      tableSlot.replaceChildren(h("p", { class: "app-sub" }, `Carregando ${name}...`));
      currentData = await api(`databases/${d.id}/tables/${encodeURIComponent(name)}`);
      renderRows();
    };

    for (const t of tables) {
      tabs.appendChild(h("button", { type: "button", class: "z-btn z-btn--sm", "data-table": t, "aria-pressed": String(t === activeTable), onclick: () => loadTable(t) }, t));
    }
    body.replaceChildren(tabs, filter, tableSlot);
    await loadTable(activeTable);
  } catch (err) {
    body.replaceChildren(blockError("Não foi possível ler o banco", err));
  }
}

