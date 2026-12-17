// Dialogs of agent management: add an agent of a known type, then configure name, model, effort, order and on/off.
import { formDialog } from "./crud.js";
import { configValues, configBody } from "./executors.js";

const typeOf = (types, id) => types.find((t) => t.id === id) || { label: id, efforts: [], suggestions: [] };

export async function configureAgent({ api, notify = () => {}, reload = () => {} }, executor, types) {
  const type = typeOf(types, executor.type);
  const many = executor.type === "opencode";
  const effortOpts = [{ value: "", label: "padrão" }, ...type.efforts.map((e) => ({ value: e, label: e }))];
  const tierFields = (key, label) => [
    { name: `${key}_model`, label: `${label} — modelo`, type: "text", maxlength: 320, placeholder: "vazio = padrão" },
    ...(type.efforts.length ? [{ name: `${key}_effort`, label: `${label} — esforço`, type: "select", options: effortOpts }] : []),
  ];
  const fields = [
    { name: "name", label: "Nome", type: "text", maxlength: 40 },
    { name: "model", label: "Modelo base", type: "text", maxlength: 320, placeholder: "vazio = padrão",
      hint: [many ? "Até 3, separados por vírgula: o primeiro e as reservas." : "", type.suggestions.length ? `Exemplos: ${type.suggestions.join(", ")}.` : ""].filter(Boolean).join(" ") || null },
    ...(type.efforts.length ? [{ name: "effort", label: "Esforço base", type: "select", hint: many ? "Vale só para o primeiro modelo; a reserva roda no padrão. O DeepSeek gratuito aceita low e high." : null, options: effortOpts }] : []),
    ...tierFields("junior", "Júnior"),
    ...tierFields("padrao", "Padrão"),
    ...tierFields("senior", "Sênior"),
    { name: "position", label: "Ordem no painel", type: "number" },
    { name: "enabled", label: "Ligado (aparece nas listas e pode executar)", type: "checkbox" },
  ];
  const saved = await formDialog({
    title: `Configurar ${executor.name}`, intro: `Tipo: ${type.label}. Vazio mantém o padrão do programa.`, fields, values: configValues(executor),
    onSubmit: (v) => api(`executors/${encodeURIComponent(executor.slug)}`, { method: "PATCH", body: configBody(v) }),
  });
  if (saved !== null) { notify("ok", "Agente salvo", saved && saved.name ? saved.name : ""); reload(); }
  return saved;
}

export async function addAgent(ctx, types) {
  const { api, reload = () => {} } = ctx;
  const created = await formDialog({
    title: "Adicionar agente", intro: "O tipo define o programa que roda. Depois você escolhe modelo e esforço.", submitLabel: "Adicionar",
    fields: [
      { name: "type", label: "Tipo", type: "select", options: types.map((t) => ({ value: t.id, label: t.label })) },
      { name: "name", label: "Nome", type: "text", maxlength: 40, placeholder: "Ex.: Grok Opus" },
    ],
    values: { type: types[0] ? types[0].id : "", name: "" },
    validate: (v) => (v.name.trim().length < 2 ? { name: "Nome: no mínimo 2 caracteres." } : {}),
    onSubmit: (v) => api("executors", { method: "POST", body: { name: v.name.trim(), type: v.type } }),
  });
  if (created === null) return null;
  reload();
  await configureAgent(ctx, created, types);
  return created;
}
