// Agentes · Skills: o acervo do z-skills (fonte de verdade), quem tem cada skill instalada e o que está fora dele.
// Editar abre a mesma janela de tela cheia do Conhecimento. Quem grava é o servidor (skills_sync): a tela pede e acompanha.
import { h } from "./dom.js";
import { button, alertBox, confirmDialog } from "./ui.js";
import { formDialog } from "./crud.js";
import { docWindow } from "./doc-window.js";
import { docEditor } from "./doc-editor.js";
import { searchBox, filterList, installSlashShortcut } from "./smart-search.js";
import { skillTextContext } from "./agent-ask.js";
import { errorMessage } from "./errors.js";

export const MAX_DESCRIPTION = 1024;
// Os agentes (nome e se recebem cópia pela tela) vêm do servidor, junto com o acervo.
const labels = new Map();
const knowAgents = (list) => { for (const a of list || []) labels.set(a.id, a.label); };
export const agentLabel = (a) => labels.get(a) || a;
export const STATUS_FILTERS = [
  { value: "", label: "todas" }, { value: "diferente", label: "desatualizadas em algum agente" },
  { value: "sem", label: "não instaladas em nenhum" }, { value: "fora", label: "fora do z-skills" },
];

export const matchesKind = (s, kind) => !kind || (s.kind || "skill") === kind;
export const matchesTheme = (s, theme) => !theme || s.theme === theme;
export const matchesStatus = (s, f) => !f || (f === "fora" ? s.source === "fora"
  : f === "diferente" ? s.installed.some((i) => i.state === "diferente")
  : (s.kind || "skill") === "skill" && s.source === "z-skills" && !s.installed.length);

export const matchesAgent = (s, agent) => !agent || s.installed.some((i) => i.agent === agent);

export function summary(skills) {
  const ours = skills.filter((s) => s.source === "z-skills" && (s.kind || "skill") === "skill");
  return { total: ours.length, diferente: ours.filter((s) => matchesStatus(s, "diferente")).length,
    sem: ours.filter((s) => matchesStatus(s, "sem")).length, fora: skills.filter((s) => s.source === "fora").length,
    fluxos: skills.filter((s) => s.kind === "fluxo").length };
}

/** Troca (ou cria) o `description` do cabeçalho sem tocar no resto do texto. */
export function setDescription(text, description, key = "description") {
  const lines = String(text).split("\n");
  if (lines[0].trim() !== "---") return text;
  const end = lines.findIndex((l, i) => i > 0 && l.trim() === "---");
  if (end < 0) return text;
  const value = String(description).replace(/\s+/g, " ").trim();
  // o leitor dos fluxos nos bots não entende aspas: `quando` vai sem elas
  const entry = key === "description" ? `${key}: ${JSON.stringify(value)}` : `${key}: ${value}`;
  const at = lines.findIndex((l, i) => i > 0 && i < end && l.startsWith(`${key}:`));
  if (at < 0) { lines.splice(end, 0, entry); return lines.join("\n"); }
  let stop = at + 1;
  while (stop < end && (/^\s/.test(lines[stop]) || !lines[stop].trim())) stop += 1; // bloco >- em várias linhas
  lines.splice(at, stop - at, entry);
  return lines.join("\n");
}

export function getDescription(text, key = "description") {
  const lines = String(text).split("\n");
  if (lines[0].trim() !== "---") return "";
  const end = lines.findIndex((l, i) => i > 0 && l.trim() === "---");
  const at = lines.findIndex((l, i) => i > 0 && i < end && l.startsWith(`${key}:`));
  if (end < 0 || at < 0) return "";
  let value = lines[at].slice(key.length + 1).trim();
  if (/^[>|]/.test(value)) {
    const block = [];
    for (let i = at + 1; i < end && (/^\s/.test(lines[i]) || !lines[i].trim()); i += 1) block.push(lines[i].trim());
    return block.filter(Boolean).join(" ");
  }
  if (value.length > 1 && value[0] === '"' && value.endsWith('"')) { try { return JSON.parse(value); } catch (_) { return value.slice(1, -1); } }
  return value.length > 1 && value[0] === "'" && value.endsWith("'") ? value.slice(1, -1).replace(/''/g, "'") : value;
}

const wait = (ms) => new Promise((r) => setTimeout(r, ms));

/** Pede uma mudança e acompanha até o servidor aplicar (normalmente poucos segundos). Levanta com o motivo se recusar. */
export async function requestChange(api, body, { tries = 90, every = 1000 } = {}) {
  const { id } = await api("skills/requests", { method: "POST", body });
  for (let i = 0; i < tries; i += 1) {
    const r = await api(`skills/requests/${id}`);
    if (r.state === "done") return r.message;
    if (r.state === "failed") throw new Error(r.message);
    await wait(every);
  }
  throw new Error("O serviço de skills não respondeu. O pedido ficou guardado e será aplicado quando ele voltar.");
}

const failure = (err) => (err && err.status === 403 ? "Só a sua sessão (hil) pode mudar skills." : (err && err.status ? errorMessage(err) : String((err && err.message) || err)));

const view = { q: "", status: "", agent: "", theme: "", kind: "" }; // sobrevive ao redesenho periódico da tela

const badge = (i) => h("span", { class: "app-sk__badge", "data-state": i.state, title: i.state === "em_dia" ? `${agentLabel(i.agent)}: igual ao z-skills` : i.state === "diferente" ? `${agentLabel(i.agent)}: diferente do z-skills` : `${agentLabel(i.agent)}: fora do z-skills` },
  agentLabel(i.agent), i.state === "diferente" ? " ≠" : i.state === "em_dia" ? " ✓" : "");

function skillCard(s, deps) {
  const flow = s.kind === "fluxo";
  const open = () => (s.source === "fora" ? adopt(s, deps) : openSkill(s.id, deps));
  const badges = flow
    ? [h("span", { class: "app-sk__badge", "data-state": "fluxo" }, `fluxo · ${s.steps} passos`),
      s.problems && s.problems.length ? h("span", { class: "app-sk__badge", "data-state": "diferente", title: s.problems.join("; ") }, "precisa de ajuste") : null,
      s.missing && s.missing.length ? h("span", { class: "app-sk__badge", "data-state": "diferente", title: s.missing.join(", ") }, `cita ${s.missing.length} skill que não existe`) : null]
    : s.installed.length ? s.installed.map(badge) : [h("span", { class: "app-sk__badge", "data-state": "sem" }, "não instalada")];
  return h("li", { class: "app-sk__item", "data-skill": s.id, "data-source": s.source, "data-kind": s.kind },
    h("button", { type: "button", class: "app-sk__open", onclick: open, "aria-label": `${s.source === "fora" ? "Ver" : "Editar"} ${s.name}` },
      h("strong", { class: "app-sk__name" }, flow ? s.title : s.name),
      h("span", { class: "app-sk__desc" }, s.description || (flow ? "Sem o campo quando: o bot não sabe quando usar." : "Sem descrição: os agentes não sabem quando usar.")),
      h("span", { class: "app-sk__badges" }, badges)));
}

/** `deps`: { api, notify, reload, askAgent }. */
export function skillsView(data, deps) {
  knowAgents(data.agents);
  const all = data.skills || [];
  const counts = summary(all);
  const slot = h("div", { class: "z-stack z-gap-4" });
  const themes = data.themes || [];
  const themeBar = h("div", { class: "app-sk__themes", role: "group", "aria-label": "Tema" });
  const kindBar = h("div", { class: "app-sk__themes", role: "group", "aria-label": "Tipo" });
  const chip = (label, n, on, onclick) => h("button", { type: "button", class: "app-sk__stat", "aria-pressed": String(on), onclick }, `${label} `, h("strong", null, String(n)));
  const paint = () => {
    const base = all.filter((s) => matchesStatus(s, view.status) && matchesAgent(s, view.agent))
      .filter((s) => !view.q.trim() || filterList([s], view.q, (x) => [x.name, x.title, x.description, x.category, ...x.installed.map((i) => agentLabel(i.agent))]).length);
    const inKind = base.filter((s) => matchesKind(s, view.kind));
    const inTheme = base.filter((s) => matchesTheme(s, view.theme));
    const shown = inKind.filter((s) => matchesTheme(s, view.theme));
    kindBar.replaceChildren(...[["", "Tudo"], ["skill", "Skills"], ["fluxo", "Fluxos"]].map(([id, label]) =>
      chip(label, inTheme.filter((s) => matchesKind(s, id)).length, view.kind === id, () => { view.kind = id; paint(); })));
    themeBar.replaceChildren(chip("Todos os temas", inKind.length, !view.theme, () => { view.theme = ""; paint(); }),
      ...themes.map((t) => [t, inKind.filter((s) => s.theme === t.id).length]).filter(([t, n]) => n || view.theme === t.id)
        .map(([t, n]) => chip(t.label, n, view.theme === t.id, () => { view.theme = view.theme === t.id ? "" : t.id; paint(); })));
    const groups = themes.map((t) => [t, shown.filter((s) => s.theme === t.id)]).filter(([, list]) => list.length);
    slot.replaceChildren(
      h("p", { class: "app-sub", "aria-live": "polite" }, `${shown.length} de ${all.length}`),
      ...(groups.length ? groups.map(([t, list]) => h("section", { "aria-label": t.label, "data-theme-group": t.id },
        h("h3", { class: "app-sk__category" }, t.label, h("span", { class: "app-sub" }, ` ${list.length}`)),
        ...[["fluxo", "Fluxos"], ["skill", "Skills"]].map(([kind, label]) => {
          const part = list.filter((s) => matchesKind(s, kind));
          return part.length ? h("div", { class: "app-sk__part" }, h("h4", { class: "app-sk__kind" }, label), h("ul", { class: "app-sk__grid" }, part.map((s) => skillCard(s, deps)))) : null;
        })))
        : [h("p", { class: "app-sub" }, "Nada com esses filtros.")]));
  };
  const search = searchBox({ id: "skills-busca", value: view.q, placeholder: "Buscar por nome, assunto ou agente", onInput: (q) => { view.q = q; paint(); } });
  installSlashShortcut(() => (search.isConnected !== false ? search : null));
  const select = (label, value, options, onChange) => {
    const s = h("select", { "aria-label": label }, options.map((o) => h("option", { value: o.value }, o.label)));
    s.value = value;
    s.addEventListener("change", () => onChange(s.value));
    return h("label", { class: "z-field" }, h("span", { class: "z-field__label" }, label), h("span", { class: "z-input z-select" }, s));
  };
  const quick = (label, n, status) => (n ? h("button", { type: "button", class: "app-sk__stat", "data-state": status, "aria-pressed": String(view.status === status),
    onclick: (e) => { view.status = view.status === status ? "" : status; statusSelect.querySelector("select").value = view.status; for (const b of e.currentTarget.parentNode.querySelectorAll("button")) b.setAttribute("aria-pressed", String(b.getAttribute("data-state") === view.status)); paint(); } },
    h("strong", null, String(n)), ` ${label}`) : null);
  const statusSelect = select("Situação", view.status, STATUS_FILTERS, (v) => { view.status = v; paint(); });
  paint();
  return h("div", { class: "z-stack z-gap-3" },
    h("p", { class: "app-sub" }, "O z-skills é a fonte: o que você salvar aqui é gravado, commitado e enviado. Copiar para um agente é um clique dentro da skill."),
    h("div", { class: "app-sk__stats" }, h("span", { class: "app-sk__stat" }, h("strong", null, String(counts.total)), " skills e ", h("strong", null, String(counts.fluxos)), " fluxos no z-skills"),
      quick("desatualizadas", counts.diferente, "diferente"), quick("sem agente", counts.sem, "sem"), quick("fora do z-skills", counts.fora, "fora")),
    h("div", { class: "app-toolbar app-filters" },
      h("div", { class: "z-field app-filters__search" }, h("label", { class: "z-field__label", for: "skills-busca" }, "Busca (/ foca, Esc limpa)"), h("span", { class: "z-input" }, search)),
      statusSelect,
      select("Agente", view.agent, [{ value: "", label: "todos" }, ...(data.agents || []).map((a) => ({ value: a.id, label: a.label }))], (v) => { view.agent = v; paint(); }),
      h("span", { class: "app-grow" }),
      button("Criar com um agente", { small: false, onclick: () => deps.askAgent(skillTextContext(), { notify: deps.notify }) }),
      button("Novo fluxo", { small: false, onclick: () => createFlow(deps) }),
      button("Nova skill", { kind: "primary", small: false, onclick: () => createSkill(data, deps) })),
    kindBar, themeBar,
    data.sampled_at ? null : alertBox("warn", "Ainda sem inventário dos agentes", "O serviço que lê o que cada agente tem instalado não rodou. As skills do z-skills aparecem; o estado nos agentes, não."),
    slot);
}

async function createSkill(data, deps) {
  let made = null;
  await formDialog({
    title: "Nova skill", intro: "Cria a pasta no z-skills com o esqueleto e abre para você escrever. A descrição é o que faz o agente escolher a skill.",
    submitLabel: "Criar e abrir",
    fields: [
      { name: "name", label: "Nome (pasta)", placeholder: "resumo-de-reuniao", hint: "Letras minúsculas, números e hífen." },
      { name: "category", label: "Categoria", type: "select", options: (data.categories || []).map((c) => ({ value: c, label: c })) },
      { name: "description", label: "Quando o agente deve usar", type: "textarea", rows: 3, counter: true, maxlength: MAX_DESCRIPTION, placeholder: "Use quando ... (diga também quando NÃO usar)" },
    ],
    values: { category: (data.categories || [])[0] },
    validate: (v) => ({
      ...(/^[a-z0-9][a-z0-9-]{0,63}$/.test(v.name.trim()) ? {} : { name: "Use letras minúsculas, números e hífen." }),
      ...(v.description.trim().length >= 20 ? {} : { description: "Descreva quando usar (pelo menos 20 caracteres)." }),
    }),
    onSubmit: async (v) => {
      try {
        await requestChange(deps.api, { op: "create", name: v.name.trim(), category: v.category, description: v.description.trim() });
      } catch (err) { throw new Error(failure(err)); }
      made = `${v.category}/${v.name.trim()}/SKILL.md`;
    },
    mapError: (err) => ({ general: (err && err.message) || "falha ao criar", fields: {} }),
  });
  if (made) { deps.reload(); openSkill(made, deps); }
}

async function createFlow(deps) {
  let made = null;
  await formDialog({
    title: "Novo fluxo", intro: "Um fluxo é a receita de uma tarefa: passos numerados, cada um com as skills que usa. Cria o esqueleto e abre para você escrever.",
    submitLabel: "Criar e abrir",
    fields: [
      { name: "name", label: "Nome do arquivo", placeholder: "gerar-capa-de-artigo", hint: "Letras minúsculas, números e hífen." },
      { name: "description", label: "Quando usar", type: "textarea", rows: 3, counter: true, maxlength: 300, placeholder: "o usuário pedir ..." },
    ],
    validate: (v) => ({
      ...(/^[a-z0-9][a-z0-9-]{0,63}$/.test(v.name.trim()) ? {} : { name: "Use letras minúsculas, números e hífen." }),
      ...(v.description.trim().length >= 10 ? {} : { description: "Diga quando usar (pelo menos 10 caracteres)." }),
    }),
    onSubmit: async (v) => {
      try { await requestChange(deps.api, { op: "create", name: v.name.trim(), category: "fluxos", description: v.description.trim() }); } catch (err) { throw new Error(failure(err)); }
      made = `fluxos/${v.name.trim()}.md`;
    },
    mapError: (err) => ({ general: (err && err.message) || "falha ao criar", fields: {} }),
  });
  if (made) { deps.reload(); openSkill(made, deps); }
}

/** Skill que existe num agente mas não no acervo: diz onde está e, se for de pasta local, oferece trazer. */
async function adopt(s, deps) {
  const local = s.installed.find((i) => i.local);
  if (!local) {
    await confirmDialog({ title: `${s.name} está fora do z-skills`, confirmLabel: "Entendi",
      body: `Ela é lida por: ${s.installed.map((i) => agentLabel(i.agent)).join(", ")}. O instalador busca o arquivo no repositório de origem, então movê-la exige mudar o instalador junto. Peça a um agente para fazer as duas coisas.` });
    return;
  }
  await formDialog({
    title: `Trazer ${s.name} para o z-skills`, intro: `Copia a pasta que o ${agentLabel(local.agent)} usa hoje para o acervo, com entrada no catálogo.`, submitLabel: "Trazer",
    fields: [{ name: "category", label: "Categoria", type: "select", options: ["engenharia", "operacao", "conteudo/textos", "conteudo/localizacao", "midia/audio", "midia/imagem", "midia/video"].map((c) => ({ value: c, label: c })) }],
    values: { category: "engenharia" },
    onSubmit: async (v) => {
      try { await requestChange(deps.api, { op: "import", agent: local.agent, name: s.name, category: v.category }); } catch (err) { throw new Error(failure(err)); }
    },
    mapError: (err) => ({ general: (err && err.message) || "falha ao trazer", fields: {} }),
  });
  deps.reload();
}

export async function openSkill(id, deps) {
  const { api, notify = () => {}, reload = () => {} } = deps;
  let skill;
  try { skill = await api(`skills/item?id=${encodeURIComponent(id)}`); } catch (err) { notify("fail", "Não foi possível abrir a skill", failure(err)); return; }
  knowAgents(skill.agents);
  const localAgents = (skill.agents || []).filter((a) => a.local).map((a) => a.id);
  let original = skill.text;
  let text = skill.text;
  let busy = false;
  const flow = skill.kind === "fluxo";
  const key = flow ? "quando" : "description";
  const problem = h("div", { class: "z-docedit__notice", role: "status" });
  const dirty = () => text !== original;

  const desc = h("textarea", { rows: 6, "aria-label": "Quando o agente deve usar", class: "app-sk__descfield" });
  const count = h("span", { class: "z-field__hint" });
  const paintCount = () => { const n = desc.value.length; count.textContent = `${n} de ${MAX_DESCRIPTION} caracteres`; count.setAttribute("data-over", String(n > MAX_DESCRIPTION)); };
  desc.value = getDescription(text, key);
  paintCount();

  const ed = docEditor({ text, label: "Texto da skill em markdown", placeholder: "Escreva a skill", onText: (t) => { text = t; if (document.activeElement !== desc) { desc.value = getDescription(t, key); paintCount(); } touch(); } });
  desc.addEventListener("input", () => { text = setDescription(text, desc.value, key); ed.setText(text); paintCount(); touch(); });

  const where = h("div", { class: "z-stack z-gap-2" });
  function paintWhere() {
    if (flow) {
      where.replaceChildren(...((skill.uses || []).length ? skill.uses.map((name) => h("div", { class: "app-sk__where", "data-state": (skill.missing || []).includes(name) ? "diferente" : "em_dia" },
        h("strong", null, name), h("span", { class: "z-field__hint" }, (skill.missing || []).includes(name) ? "não existe no z-skills" : "")))
        : [h("p", { class: "z-field__hint" }, "Nenhuma skill citada. Cite com (skills: nome) no fim do passo.")]));
      return;
    }
    const rows = [...new Set([...localAgents, ...skill.installed.map((i) => i.agent)])];
    where.replaceChildren(...rows.map((agent) => {
      const i = skill.installed.find((x) => x.agent === agent);
      const local = localAgents.includes(agent);
      const word = !i ? "não tem" : i.state === "em_dia" ? "em dia ✓" : "diferente ≠";
      return h("div", { class: "app-sk__where", "data-agent": agent, "data-state": i ? i.state : "sem" },
        h("span", null, h("strong", null, agentLabel(agent)), ` ${word}`),
        local && (!i || i.state === "diferente") ? button(i ? "Atualizar" : "Instalar", { onclick: () => act(agent, { op: "install", path: skill.id, agent }) }) : null,
        local && i && i.state === "diferente" ? button("Trazer a dele", { title: `Grava no z-skills a versão que o ${agentLabel(agent)} tem`, onclick: () => take(agent) }) : null,
        !local ? h("span", { class: "z-field__hint" }, "atualizada pelo instalador do bot") : null);
    }));
  }

  const aside = [
    h("h3", { class: "z-docedit__aside-title" }, `Quando usar (${key})`),
    h("div", { class: "z-textarea" }, desc), count,
    h("h3", { class: "z-docedit__aside-title" }, flow ? "Skills que o fluxo usa" : "Onde está instalada"), where,
    h("h3", { class: "z-docedit__aside-title" }, flow ? "Como escrever um bom fluxo" : "Como escrever uma boa skill"),
    h("p", null, h("strong", null, "Descrição: "), "diga quando usar e quando não usar; é só ela que o agente lê antes de escolher."),
    h("p", null, h("strong", null, "Corpo: "), "passos curtos, um exemplo do resultado esperado, nada que o agente já saiba."),
    h("p", null, h("strong", null, "Nunca: "), "senha, chave ou dado pessoal."),
    skill.files && skill.files.length ? h("p", { class: "z-field__hint" }, `Outros arquivos na pasta: ${skill.files.join(", ")}`) : null,
  ];

  const win = docWindow({
    title: flow ? skill.title : skill.name, crumbs: [{ label: "Agentes", href: "#/agentes" }, { label: "Skills", href: "#/agentes/skills" }, { label: `${skill.category} / ${skill.name}` }],
    notice: problem, toolbar: ed.toolbar, tabs: ed.tabs, onTab: ed.onTab, footer: ed.meta, aside,
    ask: { label: "Pedir a um agente", title: "Um agente melhora ou reescreve esta skill, commita e envia", onclick: () => deps.askAgent(skillTextContext({ skill }), { notify }) },
    primary: { label: "Salvar", disabled: true, onclick: () => save() },
    isDirty: dirty,
    confirmClose: () => confirmDialog({ title: "Fechar sem salvar?", body: "Há mudanças que ainda não foram salvas nesta skill.", confirmLabel: "Fechar sem salvar", danger: true }),
  });
  function touch() { win.setPrimary({ label: "Salvar", disabled: busy || !dirty() }); }
  win.dlg.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); } });
  paintWhere();

  async function refresh() {
    skill = await api(`skills/item?id=${encodeURIComponent(id)}`);
    paintWhere();
    reload();
  }

  async function run(label, body) {
    if (busy) return null;
    busy = true;
    touch();
    problem.replaceChildren(alertBox("info", label, "O servidor está aplicando."));
    try {
      const message = await requestChange(api, body);
      problem.replaceChildren(alertBox("ok", "Pronto", message));
      return message;
    } catch (err) {
      problem.replaceChildren(alertBox("fail", "Não foi possível", `${failure(err)} O que você escreveu continua aqui.`));
      return null;
    } finally {
      busy = false;
      touch();
    }
  }

  async function save() {
    if (busy || !dirty()) return;
    const sent = text;
    win.setPrimary({ label: "Salvando…", disabled: true });
    const done = await run("Salvando no z-skills", { op: "save", path: skill.id, text: sent, base_sha: skill.sha });
    if (done === null) return;
    original = sent;
    await refresh();
    notify("ok", "Skill salva", `${skill.name}: ${done}`);
    touch();
  }

  async function act(agent, body) {
    if (dirty()) { problem.replaceChildren(alertBox("warn", "Salve antes", "A cópia para o agente usa o que está gravado no z-skills.")); return; }
    if (await run(`Copiando para o ${agentLabel(agent)}`, body) !== null) await refresh();
  }

  async function take(agent) {
    if (dirty()) { problem.replaceChildren(alertBox("warn", "Salve ou descarte antes", "Trazer a versão do agente substitui o texto desta skill.")); return; }
    const ok = await confirmDialog({ title: `Trazer a versão do ${agentLabel(agent)}?`, body: "Ela substitui a do z-skills. A versão atual continua no histórico do git.", confirmLabel: "Trazer" });
    if (!ok || await run(`Trazendo a versão do ${agentLabel(agent)}`, { op: "import", agent, name: skill.name }) === null) return;
    await refresh();
    original = text = skill.text;
    ed.setText(text);
    desc.value = getDescription(text, key);
    paintCount();
    touch();
  }
}
