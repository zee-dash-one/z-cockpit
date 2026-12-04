// Bancos: registry of databases. Register, request a check, remove from the registry (the file is never touched).
import { api } from "/cockpit/lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { loadAll, errorMessage } from "../lib/errors.js";
import { chip, levelChip, ageBadge, blockError, dataTable, button, alertBox, confirmDialog } from "../lib/ui.js";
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
      h("div", { class: "app-toolbar" }, h("span", { class: "app-grow" }), r.databases.data.sampled_at ? ageBadge({ at: r.databases.data.sampled_at, live: true }) : null,
        button("Registrar banco", { kind: "primary", small: false, onclick: () => register(ctx, slugs) })),
      alertBox("info", "Remover do registro não toca no arquivo", "O banco continua no disco; só deixa de ser monitorado. Só o dono (sessão humana) registra e remove."),
      dataTable({
        title: "Bancos registrados", label: "Bancos registrados", searchLabel: "Buscar banco", keep: "dbs-admin", rows: dbs, pageSize: 10, emptyText: "Nenhum banco registrado.",
        columns: [
          { label: "Banco", value: (d) => d.label || "", cell: (d) => h("div", { class: "app-stack-tight" }, h("span", { class: "app-break" }, d.label || `banco ${d.id}`),
            h("span", { class: "app-sub" }, `${d.engine} · ${d.scope}${d.role ? ` · ${d.role}` : ""}${d.critical ? " · crítico" : ""}`), d.path ? h("span", { class: "app-sub app-mono" }, d.path) : null) },
          { label: "Projeto", value: (d) => d.project || "", cell: (d) => d.project || "sem projeto" },
          { label: "Sinal", value: (d) => levelInfo(d.level).word, cell: (d) => h("div", { class: "app-stack-tight" }, levelChip(d.level), flags(d), h("span", { class: "app-sub" }, d.reason || "")) },
          { label: "Tamanho", num: true, value: (d) => (d.stats && d.stats.total_bytes) ?? -1, cell: (d) => (d.stats ? sizeText(d.stats.total_bytes) : "sem dado") },
          { label: "Ações", sort: false, cell: (d) => h("div", { class: "app-actions" },
            d.engine === "sqlite" ? button("Pedir check", { onclick: (e) => doWrite(ctx, e.currentTarget, async () => { const res = await api(`databases/${d.id}/check`, { method: "POST" }); if (res && res.deduped) ctx.notify("info", "Já havia um pedido", "O próximo ciclo do coletor faz o check."); }, "Check pedido", `${d.label || d.id}: o coletor mede no próximo ciclo.`) }) : null,
            button("Remover", { kind: "danger", onclick: () => remove(ctx, d) })) },
        ],
      }));
  },
};

function flags(d) {
  const out = [];
  if (d.stats && d.stats.total_bytes === 0) out.push(chip("warn", "vazio: candidato a limpeza"));
  if (/só metadados/.test(d.reason || "")) out.push(chip("info", "só metadados"));
  if (d.monitored === false) out.push(chip("neutral", "não monitorado"));
  return out.length ? h("div", { class: "app-actions" }, out) : null;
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

