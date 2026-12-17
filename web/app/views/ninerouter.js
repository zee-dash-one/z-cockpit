import { api } from "../../lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { errorMessage, loadAll } from "../lib/errors.js";
import { agoText } from "../lib/format.js";
import { runForm, formDialog, filterSelect } from "../lib/crud.js";
import { alertBox, blockError, button, dataTable, empty, panel, withBusy } from "../lib/ui.js";
import { SECTIONS } from "../lib/sections.js";

const HOME = "#/9router";
const CLOUDFLARE = "cloudflare-ai";
const LABELS = { combos: "Combos", provedores: "Provedores", modelos: "Modelos", radar: "Huggin Radar", top3: "Top 3 por provedor" };
const TASKS = [
  { value: "coding", label: "Programação" },
  { value: "reasoning", label: "Raciocínio" },
  { value: "text", label: "Texto" },
  { value: "roleplay", label: "Roleplay" },
];
const taskLabel = (task) => TASKS.find((t) => t.value === task)?.label || task || "Sem dado";
const modelIds = (value) => value.split("\n").map((line) => line.trim()).filter(Boolean);
const comboPath = (combo) => `combos/${encodeURIComponent(combo.id)}`;
const providerPath = (provider) => `providers/${encodeURIComponent(provider.id)}`;

export function comboBody(values, combo) {
  const body = { name: values.name.trim(), models: modelIds(values.models), task: values.task, auto: values.auto };
  return combo ? { ...body, revision: combo.revision } : body;
}

export function providerBody(values) {
  const body = { provider: values.provider, name: values.name.trim(), token: values.token.trim() };
  return values.provider === CLOUDFLARE ? { ...body, account_id: values.account_id.trim() } : body;
}

export function applySuggestion(models, { model, replace }) {
  if (models.includes(model)) return models;
  if (replace) return models.map((id) => id === replace ? model : id);
  return [...models, model];
}

// ---------- Pure filters per tab ----------

const modelProviderOf = (id, modelMap) => {
  const found = modelMap.get(id);
  if (found?.provider) return found.provider;
  const s = String(id || "");
  return s.includes("/") ? s.split("/")[0] : "";
};

export function filterCombos(combos, models, f = {}) {
  const list = combos || [];
  const modelMap = new Map((models || []).map((m) => [m.id, m]));
  return list.filter((c) => {
    if (f.task && c.task !== f.task) return false;
    if (f.auto === "on" && !c.auto) return false;
    if (f.auto === "off" && c.auto) return false;
    if (f.provider) {
      const hasProv = (c.models || []).some((id) => modelProviderOf(id, modelMap) === f.provider);
      if (!hasProv) return false;
    }
    return true;
  });
}

export function filterProviders(providers, f = {}) {
  return (providers || []).filter((p) => {
    if (f.provider && p.provider !== f.provider) return false;
    if (f.state === "active" && !p.enabled) return false;
    if (f.state === "inactive" && p.enabled) return false;
    if (f.checks === "on" && !p.checks) return false;
    if (f.checks === "off" && p.checks) return false;
    if (f.token === "ok" && !p.has_token) return false;
    if (f.token === "missing" && p.has_token) return false;
    return true;
  });
}

export function filterModels(models, combos, f = {}) {
  const comboList = combos || [];
  const comboMap = new Map(comboList.map((c) => [c.id, new Set(c.models || [])]));
  const allInCombos = new Set(comboList.flatMap((c) => c.models || []));
  return (models || []).filter((m) => {
    if (f.provider && m.provider !== f.provider) return false;
    if (f.combo === "__in" && !allInCombos.has(m.id)) return false;
    if (f.combo === "__out" && allInCombos.has(m.id)) return false;
    if (f.combo && f.combo !== "__in" && f.combo !== "__out" && !comboMap.get(f.combo)?.has(m.id)) return false;
    if (f.test === "ok" && !m.checked) return false;
    if (f.test === "none" && m.last_test) return false;
    if (f.test === "issue" && (!m.last_test || m.checked)) return false;
    if (f.eligible === "yes" && m.eligible === false) return false;
    if (f.eligible === "no" && m.eligible !== false) return false;
    return true;
  });
}

export function isSuggestionActionable(suggestion, combosMap) {
  const combo = combosMap.get(suggestion.combo_id);
  return !!(combo && !(combo.models || []).includes(suggestion.model) && (!suggestion.replace || (combo.models || []).includes(suggestion.replace)));
}

export function suggestionTask(suggestion, combosMap) {
  return suggestion.task || combosMap.get(suggestion.combo_id)?.task || "";
}

export function filterSuggestions(suggestions, combos, f = {}) {
  const combosMap = new Map((combos || []).map((c) => [c.id, c]));
  return (suggestions || []).filter((s) => {
    if (f.task && suggestionTask(s, combosMap) !== f.task) return false;
    if (f.combo && s.combo_id !== f.combo) return false;
    if (f.kind === "replace" && !s.replace) return false;
    if (f.kind === "add" && s.replace) return false;
    if (f.actionable === "yes" && !isSuggestionActionable(s, combosMap)) return false;
    if (f.actionable === "no" && isSuggestionActionable(s, combosMap)) return false;
    if (f.top) {
      const maxRank = Number(f.top);
      if (!Number.isFinite(s.rank) || s.rank > maxRank) return false;
    }
    if (f.provider) {
      const prov = s.provider || (String(s.model || "").includes("/") ? String(s.model).split("/")[0] : "");
      if (prov !== f.provider) return false;
    }
    return true;
  });
}

export function buildTopByProvider(data, limit = 3) {
  if (Array.isArray(data?.top_by_provider) && data.top_by_provider.length) {
    return data.top_by_provider;
  }
  const combosMap = new Map((data?.combos || []).map((c) => [c.id, c]));
  const modelsMap = new Map((data?.models || []).map((m) => [m.id, m]));
  const grouped = new Map();
  for (const s of data?.suggestions || []) {
    const task = suggestionTask(s, combosMap) || "coding";
    const m = modelsMap.get(s.model);
    const prov = s.provider || m?.provider || (String(s.model || "").includes("/") ? String(s.model).split("/")[0] : "outro");
    const key = `${task}::${prov}`;
    const byModel = grouped.get(key) || new Map();
    const prev = byModel.get(s.model);
    const rank = Number.isFinite(s.rank) ? s.rank : 9999;
    if (!prev || rank < prev.rank) {
      byModel.set(s.model, {
        task,
        task_label: taskLabel(task),
        provider: prov,
        rank,
        score: s.score ?? null,
        model: s.model,
        name: m?.name || s.model,
        checked: Boolean(m?.checked),
        status: m?.status || null,
        source_url: s.source_url || null,
        reason: s.reason || "",
      });
    }
    grouped.set(key, byModel);
  }
  const out = [];
  for (const key of [...grouped.keys()].sort()) {
    const ordered = [...grouped.get(key).values()]
      .sort((a, b) => a.rank - b.rank || a.model.localeCompare(b.model))
      .slice(0, limit);
    ordered.forEach((item, idx) => out.push({ ...item, provider_rank: idx + 1 }));
  }
  return out;
}

export function filterTopByProvider(rows, f = {}) {
  return (rows || []).filter((r) => {
    if (f.task && r.task !== f.task) return false;
    if (f.provider && r.provider !== f.provider) return false;
    if (f.checked === "ok" && !r.checked) return false;
    if (f.checked === "pending" && r.checked) return false;
    return true;
  });
}

function uniqueSorted(values) {
  return [...new Set(values.filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

function mountFilteredSection(initialState, buildControls, buildTable) {
  const state = { ...initialState };
  const host = h("div", { class: "z-stack z-gap-4" });
  const hasActive = () => Object.values(state).some((v) => v !== "");
  const set = (patch) => { Object.assign(state, patch); paint(); };
  const reset = () => { for (const k of Object.keys(state)) state[k] = ""; paint(); };

  function paint() {
    const { total, filtered, table, actions = [], banner = null } = buildTable(state, paint);
    const controls = buildControls(state, set);
    const bar = h("div", { class: "app-toolbar app-filters" },
      ...controls,
      h("span", { class: "app-grow" }),
      h("span", { class: "app-sub" }, `${filtered} de ${total}`),
      ...actions,
      hasActive() ? button("Limpar filtros", { onclick: reset }) : null);
    host.replaceChildren(...[bar, banner, table].filter(Boolean));
  }
  paint();
  return host;
}

function radarLink(url, label = "Abrir Huggin Radar") {
  if (typeof url !== "string" || !/^https?:\/\//i.test(url)) return null;
  return h("a", { class: "app-link", href: url, target: "_blank", rel: "noopener noreferrer" }, label);
}

function tabs(active) {
  return h("nav", { class: "app-tabs", "aria-label": "Abas de 9Router" },
    h("a", { class: "app-tab", href: HOME, "aria-current": active ? null : "page" }, "Visão geral"),
    SECTIONS["9router"].map((id) => h("a", { class: "app-tab", href: `${HOME}/${id}`, "aria-current": active === id ? "page" : null }, LABELS[id])));
}

function toolbar(title, action = null) {
  return h("div", { class: "app-toolbar" }, h("h2", null, title), h("span", { class: "app-grow" }), action);
}

function overview(data) {
  const { alerts, combos, providers, models, suggestions } = data;
  return [
    panel({ title: "Alertas" }, Array.isArray(alerts) ? (alerts.length ? alerts.map((alert) =>
      alertBox(({ info: "info", fail: "fail", error: "fail", danger: "fail", critical: "fail" })[alert.level] || "warn", alert.title, alert.message))
      : empty("Nenhum alerta registrado.")) : empty("Sem dados de alertas.")),
    h("div", { class: "app-stats" }, Object.entries({ combos, provedores: providers, modelos: models, radar: suggestions }).map(([id, items]) =>
      h("a", { class: "app-stat", href: `${HOME}/${id}` }, h("span", { class: "app-stat__label" }, LABELS[id]),
        h("strong", { class: "app-stat__value" }, Array.isArray(items) ? items.length : "Sem dados")))),
  ];
}

function policySummary(policy) {
  return panel({ title: "Substituição automática" },
    h("p", null, "Só ocorre nos combos em que você ativou a opção, quando há falha persistente e um substituto semelhante com teste recente aprovado."),
    policy?.failure_days != null ? h("p", { class: "app-sub" },
      `${policy.failure_days} dias de falha · até ${policy.max_score_gap} pontos de diferença · teste nas últimas ${policy.checked_hours} horas`) : null);
}

function nameField(label = "Nome") { return { name: "name", label, maxlength: 100 }; }
const tokenField = { name: "token", label: "Token do provedor", type: "password" };
const required = (values, names) => Object.fromEntries(names.filter((name) => !values[name]?.trim()).map((name) => [name, "Preencha este campo."]));
const options = (items) => [{ value: "", label: "Selecione" }, ...items];

function safeSecretError(err, fallback) {
  const message = {
    401: "A credencial foi recusada ou a sessão expirou.",
    403: "Entre no cockpit com a sessão local do Hil.",
    409: "A configuração mudou. Atualize a página e tente novamente.",
    422: "Confira os campos e tente novamente.",
    429: "Aguarde antes de tentar novamente.",
  }[err.status];
  return { fields: {}, general: message || fallback };
}

function connect(ctx, send) {
  return runForm(ctx, {
    title: "Conectar ao 9Router", submitLabel: "Conectar",
    fields: [{ name: "password", label: "Senha do painel 9Router", type: "password" }],
    validate: (values) => required(values, ["password"]),
    onSubmit: (values) => send("connect", "POST", { password: values.password }),
    mapError: (err) => safeSecretError(err, "Não foi possível conectar ao 9Router."),
  }, "9Router conectado");
}

function modelOrderPicker({ id, value, catalogModels }) {
  const models = catalogModels || [];
  let selected = modelIds(value || "");
  let provFilter = "";
  let query = "";
  const providers = uniqueSorted(models.map((m) => m.provider));
  const byId = new Map(models.map((m) => [m.id, m]));

  const root = h("div", { id, class: "z-stack z-gap-3" });
  const selectedBox = h("div", { class: "z-stack z-gap-2" });
  const catalogBox = h("div", { class: "z-stack z-gap-2" });

  Object.defineProperty(root, "value", {
    get: () => selected.join("\n"),
    set: (v) => { selected = modelIds(String(v || "")); paint(); },
  });

  const emit = () => {
    root.dispatchEvent(new Event("input", { bubbles: true }));
    root.dispatchEvent(new Event("change", { bubbles: true }));
  };

  const move = (idx, dir) => {
    const next = idx + dir;
    if (next < 0 || next >= selected.length) return;
    [selected[idx], selected[next]] = [selected[next], selected[idx]];
    paint(); emit();
  };
  const remove = (idx) => { selected.splice(idx, 1); paint(); emit(); };
  const add = (mid) => {
    const clean = String(mid || "").trim();
    if (!clean || selected.includes(clean)) return;
    selected.push(clean);
    paint(); emit();
  };

  const manualInput = h("input", { type: "text", placeholder: "Ou cole um ID manual (ex.: cloudflare-ai/@cf/...)", autocomplete: "off" });
  const manualRow = h("div", { class: "app-row" },
    h("span", { class: "z-input app-grow" }, manualInput),
    button("+ Adicionar ID", { onclick: () => { if (manualInput.value.trim()) { add(manualInput.value); manualInput.value = ""; } } }));

  const searchInput = h("input", { type: "search", placeholder: "Buscar modelo no catálogo...", autocomplete: "off", oninput: () => { query = searchInput.value.trim().toLowerCase(); paintCatalog(); } });
  const filterBar = h("div", { class: "app-toolbar app-filters" },
    providers.length ? filterSelect({ label: "Provedor", value: provFilter, onChange: (v) => { provFilter = v; paintCatalog(); }, options: [{ value: "", label: "todos" }, ...providers.map((p) => ({ value: p, label: p }))] }) : null,
    h("div", { class: "z-field app-grow" }, h("label", { class: "z-field__label" }, "Buscar"), h("span", { class: "z-input" }, searchInput)));

  function paintSelected() {
    if (!selected.length) {
      selectedBox.replaceChildren(h("p", { class: "app-sub" }, "Nenhum modelo selecionado ainda. Clique em + Adicionar abaixo."));
      return;
    }
    selectedBox.replaceChildren(...selected.map((mid, idx) => {
      const meta = byId.get(mid);
      return h("div", { class: "app-row", style: "padding: 6px 10px; border: 1px solid var(--z-border-subtle); border-radius: 6px;" },
        h("strong", { class: "app-mono" }, `#${idx + 1}`),
        h("div", { class: "app-stack-tight app-grow" },
          h("span", null, meta?.name || mid),
          h("span", { class: "app-sub app-mono" }, meta ? `${mid} · ${meta.provider}` : mid)),
        button("↑", { disabled: idx === 0, title: "Mover para cima", onclick: () => move(idx, -1) }),
        button("↓", { disabled: idx === selected.length - 1, title: "Mover para baixo", onclick: () => move(idx, 1) }),
        button("×", { title: "Remover", onclick: () => remove(idx) }));
    }));
  }

  function paintCatalog() {
    const chosen = new Set(selected);
    const list = models.filter((m) => {
      if (chosen.has(m.id)) return false;
      if (provFilter && m.provider !== provFilter) return false;
      if (query && !`${m.name || ""} ${m.id} ${m.provider || ""}`.toLowerCase().includes(query)) return false;
      return true;
    }).slice(0, 15);
    if (!list.length) {
      catalogBox.replaceChildren(h("p", { class: "app-sub" }, models.length ? "Nenhum modelo disponível para este filtro." : "Catálogo vazio."));
      return;
    }
    catalogBox.replaceChildren(...list.map((m) => h("div", { class: "app-row", style: "padding: 4px 8px; border-bottom: 1px solid var(--z-divider);" },
      h("div", { class: "app-stack-tight app-grow" },
        h("span", null, m.name || m.id),
        h("span", { class: "app-sub app-mono" }, `${m.provider} · ${m.id}${m.checked ? " · Aprovado" : ""}`)),
      button("+ Adicionar", { onclick: () => add(m.id) }))));
  }

  function paint() { paintSelected(); paintCatalog(); }
  paint();

  root.replaceChildren(...[
    selectedBox,
    models.length ? h("div", { class: "z-stack z-gap-2", style: "margin-top: 8px; padding-top: 8px; border-top: 1px solid var(--z-divider);" },
      h("span", { class: "z-field__label" }, "Adicionar do catálogo"),
      filterBar,
      h("div", { style: "max-height: 220px; overflow-y: auto;" }, catalogBox)) : null,
    manualRow,
  ].filter(Boolean));
  return root;
}

function comboEditor(ctx, send, combo, suggestion, draft = null, catalogModels = []) {
  const start = draft?.models || combo?.models || [];
  const models = suggestion ? applySuggestion(start, suggestion) : start;
  return runForm(ctx, {
    title: combo ? `Editar ${combo.name}` : "Novo combo", submitLabel: combo ? "Salvar combo" : "Criar combo",
    values: { name: draft?.name || combo?.name || "", models: models.join("\n"), task: draft?.task || combo?.task || "coding", auto: combo?.auto || false },
    fields: [nameField("Nome do combo"),
      { name: "task", label: "Tipo de tarefa", type: "select", options: TASKS },
      { name: "models", label: "Ordem dos modelos", type: "custom",
        render: ({ id, value }) => modelOrderPicker({ id, value, catalogModels }),
        hint: "Selecione os modelos do catálogo ou adicione um ID manual e ajuste a ordem de tentativa com ↑ / ↓." },
      { name: "auto", label: "Permitir substituição automática após falha persistente com substituto semelhante testado", type: "checkbox" },
    ],
    validate: (values) => {
      const errors = required(values, ["name", "models"]);
      const ids = modelIds(values.models);
      if (new Set(ids).size !== ids.length) errors.models = "Use cada modelo uma única vez.";
      return errors;
    },
    onSubmit: (values) => send(combo ? comboPath(combo) : "combos", combo ? "PATCH" : "POST", comboBody(values, combo)),
  }, combo ? "Combo atualizado" : "Combo criado");
}

function comboSection(data, ctx, send) {
  const allCombos = data.combos || [];
  const allModels = data.models || [];
  const modelMap = new Map(allModels.map((m) => [m.id, m]));
  const providers = uniqueSorted(allCombos.flatMap((c) => (c.models || []).map((id) => modelProviderOf(id, modelMap))));
  return [
    toolbar("Combos", button("Novo combo", { kind: "primary", onclick: () => comboEditor(ctx, send, null, null, null, allModels) })),
    mountFilteredSection(
      { task: "", auto: "", provider: "" },
      (f, set) => [
        filterSelect({ label: "Tarefa", value: f.task, onChange: (v) => set({ task: v }), options: [{ value: "", label: "todas" }, ...TASKS] }),
        filterSelect({ label: "Substituição auto", value: f.auto, onChange: (v) => set({ auto: v }), options: [{ value: "", label: "todas" }, { value: "on", label: "ativada" }, { value: "off", label: "desativada" }] }),
        filterSelect({ label: "Provedor", value: f.provider, onChange: (v) => set({ provider: v }), options: [{ value: "", label: "todos" }, ...providers.map((p) => ({ value: p, label: p }))] }),
      ],
      (f) => {
        const rows = filterCombos(allCombos, allModels, f);
        return {
          total: allCombos.length,
          filtered: rows.length,
          table: dataTable({ title: "Combos cadastrados", label: "Combos", keep: "9router-combos", rows, searchLabel: "Buscar combo", emptyText: "Nenhum combo encontrado.", columns: [
            { label: "Combo", value: (combo) => `${combo.name} ${(combo.models || []).join(" ")}`, cell: (combo) => combo.name },
            { label: "Ordem de tentativa", sort: false, cell: (combo) => h("ol", null, (combo.models || []).map((id) => h("li", { class: "app-mono app-break" }, id))) },
            { label: "Tarefa", value: (combo) => combo.task, cell: (combo) => TASKS.find((task) => task.value === combo.task)?.label || "Sem dado" },
            { label: "Substituição automática", value: (combo) => Number(combo.auto), cell: (combo) => combo.auto ? "Ativada" : "Desativada" },
            { label: "Ações", sort: false, cell: (combo) => button("Editar combo", { onclick: () => comboEditor(ctx, send, combo, null, null, allModels) }) },
          ] }),
        };
      },
    ),
    policySummary(data.policy),
  ];
}

function addProvider(ctx, send, types) {
  return runForm(ctx, {
    title: "Adicionar provedor", submitLabel: "Adicionar provedor",
    fields: [{ name: "provider", label: "Provedor", type: "select", options: options(types.map((type) => ({ value: type.id, label: type.name }))) },
      nameField("Nome da conta"), tokenField, { name: "account_id", label: "Account ID da Cloudflare", show: (values) => values.provider === CLOUDFLARE }],
    validate: (values) => required(values, ["provider", "name", "token", ...(values.provider === CLOUDFLARE ? ["account_id"] : [])]),
    onSubmit: (values) => send("providers", "POST", providerBody(values)),
    mapError: (err) => safeSecretError(err, "Não foi possível adicionar o provedor."),
  }, "Provedor adicionado");
}

function rotateToken(ctx, send, provider) {
  return runForm(ctx, {
    title: `Trocar token de ${provider.name}`, submitLabel: "Trocar token", fields: [tokenField],
    validate: (values) => required(values, ["token"]),
    onSubmit: (values) => send(`${providerPath(provider)}/token`, "PATCH", { token: values.token.trim() }),
    mapError: (err) => safeSecretError(err, "Não foi possível trocar o token."),
  }, "Token atualizado", provider.name);
}

function providerChecks(ctx, send, provider) {
  return runForm(ctx, {
    title: `Testes de ${provider.name}`, submitLabel: "Salvar configuração",
    intro: "Habilite testes apenas depois de confirmar que a conta tem cobrança bloqueada ou teto de gasto zero. Uma conta já cadastrada pode precisar de um novo token para fazer sondas.",
    values: { enabled: provider.checks },
    fields: [{ name: "enabled", label: "Confirmo que a conta tem cobrança bloqueada ou teto de gasto zero", type: "checkbox" }],
    onSubmit: (values) => send(`${providerPath(provider)}/checks`, "PATCH", { enabled: values.enabled }),
  }, "Configuração de testes atualizada", provider.name);
}

function providerSection(data, ctx, send) {
  const types = data.provider_types || [];
  const allProviders = data.providers || [];
  const providerNames = uniqueSorted(allProviders.map((p) => p.provider));
  return [
    toolbar("Provedores", button("Adicionar provedor", { kind: "primary", disabled: !types.length, onclick: () => addProvider(ctx, send, types) })),
    mountFilteredSection(
      { provider: "", state: "", checks: "", token: "" },
      (f, set) => [
        filterSelect({ label: "Provedor", value: f.provider, onChange: (v) => set({ provider: v }), options: [{ value: "", label: "todos" }, ...providerNames.map((p) => ({ value: p, label: p }))] }),
        filterSelect({ label: "Estado", value: f.state, onChange: (v) => set({ state: v }), options: [{ value: "", label: "todos" }, { value: "active", label: "ativa" }, { value: "inactive", label: "inativa" }] }),
        filterSelect({ label: "Testes", value: f.checks, onChange: (v) => set({ checks: v }), options: [{ value: "", label: "todos" }, { value: "on", label: "habilitados" }, { value: "off", label: "desabilitados" }] }),
        filterSelect({ label: "Token", value: f.token, onChange: (v) => set({ token: v }), options: [{ value: "", label: "todos" }, { value: "ok", label: "configurado" }, { value: "missing", label: "indisponível" }] }),
      ],
      (f) => {
        const rows = filterProviders(allProviders, f);
        return {
          total: allProviders.length,
          filtered: rows.length,
          table: dataTable({ title: "Contas cadastradas", label: "Provedores", rows, keep: "9router-providers", searchLabel: "Buscar provedor", emptyText: "Nenhum provedor encontrado.", columns: [
            { label: "Conta", value: (account) => `${account.name} ${account.provider}`, cell: (account) => h("div", { class: "app-stack-tight" }, account.name, h("span", { class: "app-sub" }, account.provider)) },
            { label: "Estado", value: (account) => Number(account.enabled), cell: (account) => account.enabled ? "Ativa" : "Inativa" },
            { label: "Token", sort: false, cell: (account) => account.has_token ? "Configurado" : "Indisponível" },
            { label: "Testes", sort: false, cell: (account) => account.checks ? "Habilitados" : "Desabilitados" },
            { label: "Ações", sort: false, cell: (account) => h("div", { class: "app-actions" },
              button("Trocar token", { onclick: () => rotateToken(ctx, send, account) }),
              account.can_check || account.checks ? button("Configurar testes", { onclick: () => providerChecks(ctx, send, account) }) : null) },
          ] }),
        };
      },
    ),
  ];
}

function addModel(ctx, send, providers) {
  const types = new Set(providers.map((account) => account.provider));
  return runForm(ctx, {
    title: "Cadastrar modelo", submitLabel: "Cadastrar modelo",
    fields: [{ name: "provider", label: "Provedor", type: "select", options: options([...types].map((value) => ({ value, label: value }))) },
      { name: "model", label: "ID do modelo no provedor", maxlength: 200 }, nameField("Nome do modelo")],
    validate: (values) => required(values, ["provider", "model", "name"]),
    onSubmit: (values) => send("models", "POST", { provider: values.provider, model: values.model.trim(), name: values.name.trim() }),
  }, "Modelo cadastrado");
}

async function testModel(ctx, send, model, accounts, btn) {
  const run = (providerId) => send("models/test", "POST", { model: model.id, ...(providerId ? { provider_id: providerId } : {}) });
  try {
    const result = accounts.length > 1 ? await formDialog({
      title: `Testar ${model.name || model.id}`, submitLabel: "Testar modelo", values: { provider_id: accounts[0].id },
      fields: [{ name: "provider_id", label: "Conta do provedor", type: "select", options: accounts.map((account) => ({ value: account.id, label: account.name })) }],
      validate: (values) => required(values, ["provider_id"]), onSubmit: (values) => run(values.provider_id),
    }) : await withBusy(btn, () => run());
    if (!result) return;
    const duration = Number.isFinite(result.latency_ms) ? `${result.latency_ms} ms` : null;
    const summary = [model.id, duration, result.detail].filter(Boolean).join(" · ");
    ctx.notify(result.ok ? "ok" : "fail", result.ok ? "Modelo respondeu" : "Falha no teste", summary);
    ctx.reload();
  } catch (err) {
    ctx.notify("fail", "Não foi possível testar o modelo", errorMessage(err));
  }
}

export function testableModels(rows, enabledProviders) {
  const checkedProviders = new Set((enabledProviders || []).filter((a) => a.enabled !== false && a.checks).map((a) => a.provider));
  return (rows || []).filter((m) => m.eligible !== false && checkedProviders.has(m.provider));
}

export async function runBatchModelTests({ models, enabledProviders, send, onProgress = () => {}, isCancelled = () => false, delayMs = 300 }) {
  const total = models.length;
  let tested = 0;
  let ok = 0;
  let failed = 0;
  let cancelled = false;
  for (let i = 0; i < total; i++) {
    if (isCancelled()) { cancelled = true; break; }
    const model = models[i];
    const accounts = (enabledProviders || []).filter((a) => a.provider === model.provider && a.checks);
    onProgress({ index: i + 1, total, model, ok, failed, done: false });
    try {
      const payload = { model: model.id, ...(accounts.length > 1 ? { provider_id: accounts[0].id } : {}) };
      const res = await send("models/test", "POST", payload);
      model.last_test = new Date().toISOString();
      if (res && res.ok) {
        model.checked = true;
        model.status = "ok";
        ok += 1;
      } else {
        model.checked = false;
        model.status = res?.status || "error";
        failed += 1;
      }
    } catch {
      model.last_test = new Date().toISOString();
      model.checked = false;
      model.status = "error";
      failed += 1;
    }
    tested += 1;
    onProgress({ index: i + 1, total, model, ok, failed, done: false });
    if (delayMs > 0 && i + 1 < total && !isCancelled()) {
      await new Promise((resolve) => setTimeout(resolve, delayMs));
    }
  }
  onProgress({ index: tested, total, model: null, ok, failed, done: true, cancelled });
  return { tested, ok, failed, cancelled };
}

function testStatus(model) {
  if (!model.last_test) return h("span", { class: "app-sub" }, "Sem teste");
  const isOk = Boolean(model.checked);
  const label = isOk ? "✓ Aprovado" : ({
    ok: "Aprovado · validade expirada",
    quota: "✗ Cota esgotada",
    auth: "✗ Falha de autenticação",
    missing: "✗ Modelo ausente",
    pending: "Em andamento",
  })[model.status] || "✗ Erro / inconclusivo";
  const color = isOk ? "color: var(--z-ok);" : model.status === "ok" || model.status === "pending" ? "color: var(--z-warn);" : "color: var(--z-fail-text, var(--z-fail));";
  return h("span", { style: color }, `${label} · ${agoText(model.last_test)}`);
}

function modelSection(data, ctx, send) {
  const providers = (data.providers || []).filter((account) => account.enabled);
  const allModels = data.models || [];
  const allCombos = data.combos || [];
  const providerNames = uniqueSorted(allModels.map((m) => m.provider));
  const combosOfModel = (modelId) => allCombos.filter((c) => (c.models || []).includes(modelId)).map((c) => c.name);
  const batch = { running: false, cancel: false, index: 0, total: 0, ok: 0, failed: 0, current: "" };

  return [
    toolbar("Modelos", button("Cadastrar modelo", { kind: "primary", disabled: !providers.length, onclick: () => addModel(ctx, send, providers) })),
    mountFilteredSection(
      { combo: "", provider: "", test: "", eligible: "" },
      (f, set) => [
        filterSelect({
          label: "Combo", value: f.combo, onChange: (v) => set({ combo: v }),
          options: [
            { value: "", label: "todos" },
            { value: "__in", label: "em algum combo" },
            { value: "__out", label: "fora de combos" },
            ...allCombos.map((c) => ({ value: c.id, label: c.name })),
          ],
        }),
        filterSelect({ label: "Provedor", value: f.provider, onChange: (v) => set({ provider: v }), options: [{ value: "", label: "todos" }, ...providerNames.map((p) => ({ value: p, label: p }))] }),
        filterSelect({
          label: "Teste", value: f.test, onChange: (v) => set({ test: v }),
          options: [{ value: "", label: "todos" }, { value: "ok", label: "aprovado" }, { value: "none", label: "sem teste" }, { value: "issue", label: "falha / expirado" }],
        }),
        filterSelect({
          label: "Catálogo", value: f.eligible, onChange: (v) => set({ eligible: v }),
          options: [{ value: "", label: "todos" }, { value: "yes", label: "elegíveis" }, { value: "no", label: "fora do catálogo" }],
        }),
      ],
      (f, repaint) => {
        const rows = filterModels(allModels, allCombos, f);
        const queue = testableModels(rows, providers);
        const startBatch = async () => {
          if (batch.running || !queue.length) return;
          Object.assign(batch, { running: true, cancel: false, index: 0, total: queue.length, ok: 0, failed: 0, current: "" });
          repaint();
          const summary = await runBatchModelTests({
            models: queue,
            enabledProviders: providers,
            send,
            isCancelled: () => batch.cancel,
            onProgress: (p) => {
              Object.assign(batch, { index: p.index, total: p.total, ok: p.ok, failed: p.failed, current: p.model?.id || "" });
              repaint();
            },
          });
          batch.running = false;
          repaint();
          const title = summary.cancelled ? "Teste em lote interrompido" : "Teste em lote concluído";
          const detail = `${summary.ok} aprovado(s) · ${summary.failed} com erro (de ${summary.tested} testados)`;
          ctx.notify(summary.failed ? "warn" : "ok", title, detail);
          ctx.reload();
        };
        const banner = batch.running
          ? h("div", { class: "app-row", role: "status", style: "padding: 8px 12px; border: 1px solid var(--z-border); border-radius: 6px; background: var(--z-surface);" },
              h("span", { class: "app-grow app-mono" }, `Testando ${batch.index}/${batch.total}: ${batch.current} · ✓ ${batch.ok} · ✗ ${batch.failed}`),
              button("Parar", { onclick: () => { batch.cancel = true; } }))
          : null;
        return {
          total: allModels.length,
          filtered: rows.length,
          banner,
          actions: [
            button(batch.running ? `Testando (${batch.index}/${batch.total})...` : `Testar filtrados (${queue.length})`, {
              kind: "primary",
              disabled: batch.running || !queue.length,
              onclick: startBatch,
            }),
          ],
          table: dataTable({ title: "Catálogo de modelos", label: "Modelos", rows, keep: "9router-models", searchLabel: "Buscar modelo", emptyText: "Nenhum modelo encontrado.", columns: [
            { label: "Modelo", value: (model) => `${model.name} ${model.id}`, cell: (model) => h("div", { class: "app-stack-tight" }, model.name || model.id, h("span", { class: "app-sub app-mono" }, model.id)) },
            { label: "Provedor", value: (model) => model.provider, cell: (model) => model.provider },
            { label: "Combos", value: (model) => combosOfModel(model.id).join(", "), cell: (model) => combosOfModel(model.id).join(", ") || "—" },
            { label: "Último teste", value: (model) => model.last_test || "", cell: testStatus },
            { label: "Ações", sort: false, cell: (model) => {
              const accounts = providers.filter((account) => account.provider === model.provider && account.checks);
              if (model.eligible === false && (!model.slug || accounts.length)) return "Oferta fora do catálogo de testes";
              return accounts.length && model.eligible !== false ? button("Testar", { disabled: batch.running, onclick: (event) => testModel(ctx, send, model, accounts, event.currentTarget) })
                : h("a", { class: "app-link", href: `${HOME}/provedores` }, "Configurar testes");
            } },
          ] }),
        };
      },
    ),
  ];
}

function radarSection(data, ctx, send) {
  const allCombos = data.combos || [];
  const allSuggestions = data.suggestions || [];
  const combos = new Map(allCombos.map((combo) => [combo.id, combo]));
  const providers = uniqueSorted(allSuggestions.map((s) => s.provider || (String(s.model || "").includes("/") ? String(s.model).split("/")[0] : "")));
  const taskKeys = uniqueSorted([...TASKS.map((t) => t.value), ...allSuggestions.map((s) => suggestionTask(s, combos))]);
  return [
    toolbar("Huggin Radar", radarLink(data.radar_url)),
    mountFilteredSection(
      { task: "", combo: "", kind: "", actionable: "", top: "", provider: "" },
      (f, set) => [
        filterSelect({ label: "Tipo de ranking", value: f.task, onChange: (v) => set({ task: v }), options: [{ value: "", label: "todos" }, ...taskKeys.map((t) => ({ value: t, label: taskLabel(t) }))] }),
        filterSelect({ label: "Combo", value: f.combo, onChange: (v) => set({ combo: v }), options: [{ value: "", label: "todos" }, ...allCombos.map((c) => ({ value: c.id, label: c.name }))] }),
        filterSelect({ label: "Tipo", value: f.kind, onChange: (v) => set({ kind: v }), options: [{ value: "", label: "todos" }, { value: "replace", label: "substituição" }, { value: "add", label: "adição nova" }] }),
        filterSelect({ label: "Interesse", value: f.actionable, onChange: (v) => set({ actionable: v }), options: [{ value: "", label: "todas" }, { value: "yes", label: "aplicáveis no combo" }, { value: "no", label: "já no combo / indisponível" }] }),
        filterSelect({ label: "Posição", value: f.top, onChange: (v) => set({ top: v }), options: [{ value: "", label: "todas" }, { value: "5", label: "Top 5" }, { value: "10", label: "Top 10" }, { value: "20", label: "Top 20" }] }),
        providers.length ? filterSelect({ label: "Provedor", value: f.provider, onChange: (v) => set({ provider: v }), options: [{ value: "", label: "todos" }, ...providers.map((p) => ({ value: p, label: p }))] }) : null,
      ].filter(Boolean),
      (f) => {
        const rows = filterSuggestions(allSuggestions, allCombos, f);
        return {
          total: allSuggestions.length,
          filtered: rows.length,
          table: dataTable({ title: "Sugestões do ranking", label: "Sugestões", rows, keep: "9router-radar", searchLabel: "Buscar sugestão", emptyText: "Nenhuma sugestão encontrada.", columns: [
            { label: "Posição", num: true, value: (suggestion) => suggestion.rank, cell: (suggestion) => suggestion.rank ?? "—" },
            { label: "Ranking", value: (suggestion) => suggestionTask(suggestion, combos), cell: (suggestion) => taskLabel(suggestionTask(suggestion, combos)) },
            { label: "Modelo", value: (suggestion) => suggestion.model, cell: (suggestion) => h("div", { class: "app-stack-tight" }, suggestion.model, radarLink(suggestion.source_url, "Ver fonte")) },
            { label: "Combo", value: (suggestion) => combos.get(suggestion.combo_id)?.name || "", cell: (suggestion) => combos.get(suggestion.combo_id)?.name || "—" },
            { label: "Motivo", sort: false, cell: (suggestion) => h("div", { class: "app-stack-tight" }, suggestion.reason,
              suggestion.replace ? h("span", { class: "app-sub" }, `Substitui ${suggestion.replace}`) : null) },
            { label: "Ações", sort: false, cell: (suggestion) => {
              const combo = combos.get(suggestion.combo_id);
              return isSuggestionActionable(suggestion, combos)
                ? button("Revisar no combo", { onclick: () => comboEditor(ctx, send, combo, suggestion, null, data.models || []) }) : "—";
            } },
          ] }),
        };
      },
    ),
    policySummary(data.policy),
  ];
}

function top3Section(data, ctx, send) {
  const allRows = buildTopByProvider(data, 3);
  const providers = uniqueSorted(allRows.map((r) => r.provider));
  const taskKeys = uniqueSorted([...TASKS.map((t) => t.value), ...allRows.map((r) => r.task)]);
  const groupModels = (provider, task) => allRows
    .filter((r) => r.provider === provider && r.task === task)
    .sort((a, b) => a.provider_rank - b.provider_rank)
    .map((r) => r.model);

  return [
    toolbar("Top 3 por provedor", radarLink(data.radar_url)),
    mountFilteredSection(
      { task: "", provider: "", checked: "" },
      (f, set) => [
        filterSelect({ label: "Tipo de ranking", value: f.task, onChange: (v) => set({ task: v }), options: [{ value: "", label: "todos" }, ...taskKeys.map((t) => ({ value: t, label: taskLabel(t) }))] }),
        filterSelect({ label: "Provedor", value: f.provider, onChange: (v) => set({ provider: v }), options: [{ value: "", label: "todos" }, ...providers.map((p) => ({ value: p, label: p }))] }),
        filterSelect({ label: "Teste", value: f.checked, onChange: (v) => set({ checked: v }), options: [{ value: "", label: "todos" }, { value: "ok", label: "aprovado" }, { value: "pending", label: "sem aprovação recente" }] }),
      ],
      (f) => {
        const rows = filterTopByProvider(allRows, f);
        return {
          total: allRows.length,
          filtered: rows.length,
          table: dataTable({
            title: "Top 3 de cada provedor por tarefa (em ordem de colocação)",
            label: "Top 3 por provedor",
            rows,
            keep: "9router-top3",
            searchLabel: "Buscar modelo ou provedor",
            emptyText: "Nenhum modelo ranqueado disponível para os filtros selecionados.",
            columns: [
              { label: "Provedor", value: (row) => row.provider, cell: (row) => row.provider },
              { label: "Ranking", value: (row) => row.task, cell: (row) => taskLabel(row.task) },
              { label: "Colocação", num: true, value: (row) => row.provider_rank, cell: (row) => `#${row.provider_rank} (geral #${row.rank})` },
              { label: "Modelo", value: (row) => `${row.name} ${row.model}`, cell: (row) => h("div", { class: "app-stack-tight" }, row.name || row.model, h("span", { class: "app-sub app-mono" }, row.model), radarLink(row.source_url, "Ver fonte")) },
              { label: "Pontuação / Teste", value: (row) => row.score ?? -1, cell: (row) => {
                const pts = row.score != null ? `${String(row.score).replace(".", ",")} pts` : (row.reason || "—");
                return h("div", { class: "app-stack-tight" }, pts, h("span", { class: "app-sub" }, row.checked ? "Aprovado" : "Sem aprovação recente"));
              } },
              { label: "Ações", sort: false, cell: (row) => row.provider_rank === 1
                ? button("Criar combo Top 3", { onclick: () => comboEditor(ctx, send, null, null, { name: `${row.provider}-${row.task}-top3`, task: row.task, models: groupModels(row.provider, row.task) }, data.models || []) })
                : "—" },
            ],
          }),
        };
      },
    ),
  ];
}

const sections = { combos: comboSection, provedores: providerSection, modelos: modelSection, radar: radarSection, top3: top3Section };

export function createRouterView(request = api) {
  const send = (path, method, body) => request(`9router/${path}`, { method, body, redirectOn401: false });
  return {
    title: "9Router",
    titleFor: (route) => LABELS[route.section] ? `9Router · ${LABELS[route.section]}` : "9Router",
    load() { return loadAll({ router: () => request("9router") }); },
    render(r, route, ctx) {
      const result = r.router;
      if (!result.ok) {
        const message = [401, 403].includes(result.error?.status) ? "Entre no cockpit com a sessão local do Hil." : "Tente novamente quando o 9Router estiver disponível.";
        return h("div", { class: "app-screen" }, blockError("9Router indisponível", result.error, message));
      }
      const data = result.data;
      if (!data.connected) {
        return h("div", { class: "app-screen" }, panel({ title: "Conexão com o 9Router" },
          data.detail ? alertBox("warn", "9Router desconectado", data.detail) : null,
          (data.alerts || []).map((alert) => alertBox("warn", alert.title, alert.message)),
          h("p", null, "Use a senha do painel 9Router para conectar. As chaves da API são configuradas na aba Provedores."),
          h("div", { class: "app-actions" }, button("Conectar", { kind: "primary", onclick: () => connect(ctx, send) }), radarLink(data.radar_url))));
      }
      const section = sections[route.section];
      const disconnect = button("Desconectar", { onclick: async (event) => {
        try {
          await withBusy(event.currentTarget, () => send("disconnect", "POST", {}));
          ctx.notify("ok", "9Router desconectado");
          ctx.reload();
        } catch (err) {
          ctx.notify("fail", "Não foi possível desconectar", errorMessage(err));
        }
      } });
      const syncNow = button("Sincronizar agora", { onclick: () => { ctx.reload(); ctx.notify("ok", "Sincronizado com o 9Router"); } });
      return h("div", { class: "app-screen" }, tabs(route.section),
        h("div", { class: "app-toolbar" }, h("span", { class: "app-sub app-grow" }, "9Router conectado"), syncNow, disconnect),
        section ? section(data, ctx, send) : overview(data));
    },
  };
}

export default createRouterView();
