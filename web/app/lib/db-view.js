// A registered database in the full-screen document window (z-docedit): "Resumo" (what the collector measured) and
// "Dados" (read-only table browser). Filter, sort and paging run on the server over the whole table.
import { api, loginUrl } from "/cockpit/lib/cockpit-api.js";
import { h } from "./dom.js";
import { docWindow } from "./doc-window.js";
import { alertBox, kv, fullScreenModal, nextId } from "./ui.js";
import { errorMessage } from "./errors.js";
import { sizeText, dateTimeText } from "./format.js";

export const PAGE = 50;

export function rowsPath(id, table, { q = "", sort = null, dir = "asc", offset = 0 } = {}) {
  const p = new URLSearchParams({ limit: PAGE, offset });
  if (q) p.set("q", q);
  if (sort) { p.set("sort", sort); p.set("dir", dir); }
  return `databases/${id}/tables/${encodeURIComponent(table)}?${p}`;
}

const text = (v) => (v === null || v === undefined ? "—" : String(v));
const short = (v) => (text(v).length > 80 ? `${text(v).slice(0, 77)}...` : text(v));
const num = (v) => Number(v).toLocaleString("pt-BR");

/** What is useful to know about the database, straight from GET databases/{id} (nothing is recomputed here but ratios). */
export function summaryPairs(d) {
  const s = d.stats || {};
  const g = d.growth_24h;
  const qc = d.quick_check;
  const free = s.page_count ? `${((100 * (s.freelist_count || 0)) / s.page_count).toFixed(1)}%` : null;
  const when = (v) => (v ? dateTimeText(v) : null);
  const size = (v) => (v === null || v === undefined ? null : sizeText(v));
  return [
    ["Situação", d.reason], ["Projeto", d.project || "sem projeto"],
    ["Motor", [d.engine, d.scope, d.role, d.critical ? "crítico" : null].filter(Boolean).join(" · ")],
    ["Arquivo", d.path], ["Tamanho total", size(s.total_bytes)], ["Banco / WAL", s.ts ? `${size(s.size_bytes) || "—"} / ${size(s.wal_bytes) || "—"}` : null],
    ["Crescimento 24h", g ? `${g.bytes >= 0 ? "+" : "−"}${sizeText(Math.abs(g.bytes))}${g.pct === null ? "" : ` (${g.pct}%)`}` : null],
    ["Orçamento", d.budget_mb ? `${d.budget_mb} MB (${s.budget_pct ?? "?"}% usado)` : null],
    ["Tabelas", s.table_count], ["Espaço livre", free], ["Journal", s.journal_mode], ["Abre em", s.open_ms === null || s.open_ms === undefined ? null : `${s.open_ms} ms`],
    ["Integridade", qc ? `${qc.ok === null ? "não verificada" : qc.ok ? "ok" : "falhou"}${qc.ts ? ` em ${dateTimeText(qc.ts)}` : ""}${qc.ok ? "" : qc.msg ? `: ${qc.msg}` : ""}` : null],
    ["Última escrita", when(s.last_write_at)], ["Medido em", when(s.ts)], ["Erro da coleta", s.error],
  ].filter(([, v]) => v !== null && v !== undefined && v !== "");
}

/** The grid. onSort(column) and onRow(row) are the only interactions. */
export function dataGrid(data, { sort = null, dir = "asc", onSort, onRow }) {
  const head = data.columns.map((c) => {
    const hidden = data.masked.includes(c);
    const state = sort === c ? (dir === "desc" ? "descending" : "ascending") : "none";
    return h("th", { scope: "col", "aria-sort": hidden ? undefined : state },
      hidden ? c : h("button", { type: "button", class: "z-table__sort", onclick: () => onSort(c) }, c, sort === c ? (dir === "desc" ? " ↓" : " ↑") : ""));
  });
  const body = data.rows.map((r, i) => h("tr", null,
    h("td", null, h("button", { type: "button", class: "z-btn z-btn--sm", "aria-label": `Ver registro ${data.offset + i + 1}`, onclick: () => onRow(r) }, "ver")),
    data.columns.map((c) => h("td", null, short(r[c])))));
  return h("div", { class: "app-db-grid", role: "region", "aria-label": `Dados de ${data.table}`, tabindex: "0" },
    h("table", { class: "z-table" }, h("thead", null, h("tr", null, h("th", { scope: "col" }, ""), head)), h("tbody", null, body)));
}

function showRow(table, row) {
  fullScreenModal({ title: table, subtitle: "Registro completo (somente leitura)",
    body: h("div", { class: "z-stack z-gap-3" }, Object.entries(row).map(([k, v]) =>
      h("div", { class: "z-stack z-gap-1" }, h("span", { class: "app-sub app-mono" }, k), h("pre", { class: "app-change" }, text(v))))) });
}

function failure(title, err) {
  if (err && (err.status === 401 || err.status === 403)) {
    return alertBox("warn", "Os dados só abrem com o seu login", h("a", { class: "app-link", href: loginUrl() }, "Entrar no cockpit"));
  }
  return alertBox("fail", title, errorMessage(err));
}

function browser(d) {
  if (d.engine !== "sqlite") return alertBox("info", "Sem leitura de dados", "Só bancos SQLite podem ser lidos pelo cockpit.");
  if (d.monitor === "metadata") return alertBox("info", "Banco só de metadados", "O cockpit nunca abre este arquivo.");
  const root = h("div", { class: "z-stack z-gap-3 app-db" });
  const slot = h("div", { class: "z-stack z-gap-2" }, h("p", { class: "app-sub" }, "Carregando tabelas..."));
  const state = { table: null, q: "", sort: null, dir: "asc", offset: 0 };
  let seq = 0;
  let timer = null;

  async function load() {
    const mine = ++seq;
    slot.setAttribute("aria-busy", "true");
    try {
      const data = await api(rowsPath(d.id, state.table, state));
      if (mine !== seq) return; // an older answer must not replace a newer one
      const last = data.offset + data.rows.length;
      const nav = (label, offset, disabled) => h("button", { type: "button", class: "z-btn z-btn--sm", disabled, onclick: () => { state.offset = offset; load(); } }, label);
      slot.replaceChildren(
        h("div", { class: "app-toolbar" }, h("span", { class: "app-sub", role: "status" }, data.total ? `${num(data.offset + 1)}–${num(last)} de ${num(data.total)}` : "Nenhum registro."),
          h("span", { class: "app-grow" }), nav("Anterior", Math.max(0, data.offset - PAGE), data.offset === 0), nav("Próxima", data.offset + PAGE, last >= data.total)),
        dataGrid(data, { sort: state.sort, dir: state.dir, onRow: (r) => showRow(state.table, r), onSort: (c) => {
          state.dir = state.sort === c && state.dir === "asc" ? "desc" : "asc";
          state.sort = c; state.offset = 0; load();
        } }));
    } catch (err) {
      if (mine === seq) slot.replaceChildren(failure("Não foi possível ler a tabela", err));
    } finally {
      if (mine === seq) slot.removeAttribute("aria-busy");
    }
  }

  (async () => {
    try {
      const { tables } = await api(`databases/${d.id}/tables`);
      if (!tables.length) { root.replaceChildren(alertBox("info", "Sem tabelas", "Este banco não tem tabelas.")); return; }
      state.table = tables[0];
      const sid = nextId("db-table"), fid = nextId("db-filter");
      const select = h("select", { id: sid }, tables.map((t) => h("option", { value: t }, t)));
      select.addEventListener("change", () => { Object.assign(state, { table: select.value, q: "", sort: null, dir: "asc", offset: 0 }); filter.value = ""; load(); });
      const filter = h("input", { id: fid, type: "search", placeholder: "Texto em qualquer coluna", autocomplete: "off", spellcheck: "false", maxlength: 200 });
      filter.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { state.q = filter.value; state.offset = 0; load(); }, 300); });
      const field = (id, label, control, cls) => h("div", { class: "z-field" }, h("label", { class: "z-field__label", for: id }, label), h("span", { class: cls }, control));
      root.replaceChildren(h("div", { class: "app-filters" }, field(sid, `Tabela (${tables.length})`, select, "z-input z-select"), field(fid, "Filtrar", filter, "z-input")), slot);
      load();
    } catch (err) {
      root.replaceChildren(failure("Não foi possível ler o banco", err));
    }
  })();
  root.replaceChildren(slot);
  return root;
}

export function openDatabase(item) {
  const name = item.label || `Banco #${item.id}`;
  const summary = h("div", { class: "z-stack z-gap-3" }, kv(summaryPairs(item)));
  let data = null;
  const dataSlot = h("div", { class: "z-stack z-gap-3" });
  const win = docWindow({ title: name, crumbs: [{ label: "Bancos" }, { label: name }],
    tabs: [{ id: "resumo", label: "Resumo", panel: summary }, { id: "dados", label: "Dados", panel: dataSlot }],
    onTab: (id) => { if (id === "dados" && !data) { data = browser(item); dataSlot.replaceChildren(data); } } });
  win.dlg.classList.add("app-db-window"); // no aside: use the whole width, as the task window does
  api(`databases/${item.id}`).then((full) => summary.replaceChildren(kv(summaryPairs(full))))
    .catch((err) => summary.appendChild(failure("Histórico indisponível", err)));
}
