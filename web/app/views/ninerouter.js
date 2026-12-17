import { api } from "../../lib/cockpit-api.js";
import { h } from "../lib/dom.js";
import { errorMessage, loadAll } from "../lib/errors.js";
import { agoText } from "../lib/format.js";
import { runForm, formDialog } from "../lib/crud.js";
import { alertBox, blockError, button, dataTable, empty, panel, withBusy } from "../lib/ui.js";
import { SECTIONS } from "../lib/sections.js";

const HOME = "#/9router";
const CLOUDFLARE = "cloudflare-ai";
const LABELS = { combos: "Combos", provedores: "Provedores", modelos: "Modelos", radar: "Huggin Radar" };
const TASKS = [{ value: "coding", label: "Programação" }, { value: "reasoning", label: "Raciocínio" }];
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

function comboEditor(ctx, send, combo, suggestion) {
  const start = combo?.models || [];
  const models = suggestion ? applySuggestion(start, suggestion) : start;
  return runForm(ctx, {
    title: combo ? `Editar ${combo.name}` : "Novo combo", submitLabel: combo ? "Salvar combo" : "Criar combo",
    values: { name: combo?.name || "", models: models.join("\n"), task: combo?.task || "coding", auto: combo?.auto || false },
    fields: [nameField("Nome do combo"),
      { name: "task", label: "Tipo de tarefa", type: "select", options: TASKS },
      { name: "models", label: "Ordem dos modelos", type: "textarea", rows: 6,
        hint: "Use um ID por linha, igual ao exibido em Modelos. Insira, remova ou mova linhas para ajustar a ordem de tentativa." },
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
  return [
    toolbar("Combos", button("Novo combo", { kind: "primary", onclick: () => comboEditor(ctx, send) })),
    dataTable({ title: "Combos cadastrados", label: "Combos", keep: "9router-combos", rows: data.combos || [], searchLabel: "Buscar combo", emptyText: "Nenhum combo cadastrado.", columns: [
      { label: "Combo", value: (combo) => `${combo.name} ${(combo.models || []).join(" ")}`, cell: (combo) => combo.name },
      { label: "Ordem de tentativa", sort: false, cell: (combo) => h("ol", null, (combo.models || []).map((id) => h("li", { class: "app-mono app-break" }, id))) },
      { label: "Tarefa", value: (combo) => combo.task, cell: (combo) => TASKS.find((task) => task.value === combo.task)?.label || "Sem dado" },
      { label: "Substituição automática", value: (combo) => Number(combo.auto), cell: (combo) => combo.auto ? "Ativada" : "Desativada" },
      { label: "Ações", sort: false, cell: (combo) => button("Editar combo", { onclick: () => comboEditor(ctx, send, combo) }) },
    ] }),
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
  return [toolbar("Provedores", button("Adicionar provedor", { kind: "primary", disabled: !types.length, onclick: () => addProvider(ctx, send, types) })),
    dataTable({ title: "Contas cadastradas", label: "Provedores", rows: data.providers || [], keep: "9router-providers", searchLabel: "Buscar provedor", emptyText: "Nenhum provedor cadastrado.", columns: [
      { label: "Conta", value: (account) => `${account.name} ${account.provider}`, cell: (account) => h("div", { class: "app-stack-tight" }, account.name, h("span", { class: "app-sub" }, account.provider)) },
      { label: "Estado", value: (account) => Number(account.enabled), cell: (account) => account.enabled ? "Ativa" : "Inativa" },
      { label: "Token", sort: false, cell: (account) => account.has_token ? "Configurado" : "Indisponível" },
      { label: "Testes", sort: false, cell: (account) => account.checks ? "Habilitados" : "Desabilitados" },
      { label: "Ações", sort: false, cell: (account) => h("div", { class: "app-actions" },
        button("Trocar token", { onclick: () => rotateToken(ctx, send, account) }),
        account.can_check || account.checks ? button("Configurar testes", { onclick: () => providerChecks(ctx, send, account) }) : null) },
    ] })];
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

function testStatus(model) {
  if (!model.last_test) return "Sem teste";
  const status = model.checked ? "Aprovado" : ({
    ok: "Aprovado · validade expirada",
    quota: "Cota esgotada",
    auth: "Falha de autenticação",
    missing: "Modelo ausente",
    pending: "Em andamento",
  })[model.status] || "Inconclusivo";
  return `${status} · ${agoText(model.last_test)}`;
}

function modelSection(data, ctx, send) {
  const providers = (data.providers || []).filter((account) => account.enabled);
  return [toolbar("Modelos", button("Cadastrar modelo", { kind: "primary", disabled: !providers.length, onclick: () => addModel(ctx, send, providers) })),
    dataTable({ title: "Catálogo de modelos", label: "Modelos", rows: data.models || [], keep: "9router-models", searchLabel: "Buscar modelo", emptyText: "Nenhum modelo disponível.", columns: [
      { label: "Modelo", value: (model) => `${model.name} ${model.id}`, cell: (model) => h("div", { class: "app-stack-tight" }, model.name || model.id, h("span", { class: "app-sub app-mono" }, model.id)) },
      { label: "Provedor", value: (model) => model.provider, cell: (model) => model.provider },
      { label: "Último teste", value: (model) => model.last_test || "", cell: testStatus },
      { label: "Ações", sort: false, cell: (model) => {
        const accounts = providers.filter((account) => account.provider === model.provider && account.checks);
        if (model.eligible === false && (!model.slug || accounts.length)) return "Oferta fora do catálogo de testes";
        return accounts.length && model.eligible !== false ? button("Testar", { onclick: (event) => testModel(ctx, send, model, accounts, event.currentTarget) })
          : h("a", { class: "app-link", href: `${HOME}/provedores` }, "Configurar testes");
      } },
    ] })];
}

function radarSection(data, ctx, send) {
  const combos = new Map((data.combos || []).map((combo) => [combo.id, combo]));
  return [toolbar("Huggin Radar", radarLink(data.radar_url)),
    dataTable({ title: "Sugestões do ranking", label: "Sugestões", rows: data.suggestions || [], keep: "9router-radar", searchLabel: "Buscar sugestão", emptyText: "Nenhuma sugestão disponível.", columns: [
      { label: "Posição", num: true, value: (suggestion) => suggestion.rank, cell: (suggestion) => suggestion.rank ?? "—" },
      { label: "Modelo", value: (suggestion) => suggestion.model, cell: (suggestion) => h("div", { class: "app-stack-tight" }, suggestion.model, radarLink(suggestion.source_url, "Ver fonte")) },
      { label: "Combo", value: (suggestion) => combos.get(suggestion.combo_id)?.name || "", cell: (suggestion) => combos.get(suggestion.combo_id)?.name || "—" },
      { label: "Motivo", sort: false, cell: (suggestion) => h("div", { class: "app-stack-tight" }, suggestion.reason,
        suggestion.replace ? h("span", { class: "app-sub" }, `Substitui ${suggestion.replace}`) : null) },
      { label: "Ações", sort: false, cell: (suggestion) => {
        const combo = combos.get(suggestion.combo_id);
        return combo && !combo.models.includes(suggestion.model) && (!suggestion.replace || combo.models.includes(suggestion.replace))
          ? button("Revisar no combo", { onclick: () => comboEditor(ctx, send, combo, suggestion) }) : "—";
      } },
    ] }), policySummary(data.policy)];
}

const sections = { combos: comboSection, provedores: providerSection, modelos: modelSection, radar: radarSection };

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
      return h("div", { class: "app-screen" }, tabs(route.section),
        h("div", { class: "app-toolbar" }, h("span", { class: "app-sub app-grow" }, "9Router conectado"), disconnect),
        section ? section(data, ctx, send) : overview(data));
    },
  };
}

export default createRouterView();
