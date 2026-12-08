// "Pedir a um agente" (pure): the context of where it was opened, and the project task that carries the request.
// A new place that can ask only needs a *Context() function here.
import { localToIso } from "./forms.js";

/** Agents the person can ask: [{ value: slug, label }], filled by lib/executors.js from the registry (single source). */
export const ASK_AGENTS = [];
export const SCHEDULE_MAX_DAYS = 90;

const oneLine = (s) => String(s || "").replace(/\s+/g, " ").trim();
const item = (key, label, value) => ({ key, label, value: String(value) });
const cut = (s, max) => (s.length > max ? `${s.slice(0, max - 3)}...` : s);

/** Context of the knowledge reader: a document and, maybe, one of its sections. */
export function docContext({ project, meta, section = null, sectionTitle = null, href = null }) {
  const name = meta.title || meta.id || meta.path;
  return {
    origin: "documento", project, subject: name, docHref: href,
    items: [item("tela", "Tela", "Conhecimento"), item("projeto", "Projeto", project), item("documento", "Documento", name),
      ...(section ? [item("secao", "Seção", `${sectionTitle || section} (#${section})`)] : []), item("caminho", "Caminho", meta.path)],
  };
}

/** Context of the knowledge editor: the agent improves, summarizes or rewrites the TEXT of this document; it does not run tasks.
 *  Agents never write docs: the change comes back as a `proposta` task with the new text. */
export function docTextContext({ project, meta, href = null }) {
  const name = meta.title || meta.id || meta.path;
  return {
    origin: "documento", project, subject: `texto do documento ${name}`, docHref: href,
    items: [item("tela", "Tela", "Conhecimento (edição)"), item("projeto", "Projeto", project), item("documento", "Documento", name), item("caminho", "Caminho", meta.path),
      item("alvo", "O que mexer", "só o texto deste documento (a versão salva); não execute tarefas nem grave em .docs: proponha a mudança numa tarefa `proposta` com o texto novo")],
  };
}

/** Context of the task editor: the agent improves, summarizes or rewrites the TEXT of the task; it does not carry the task out. */
export function taskTextContext({ task, ref }) {
  return {
    origin: "tarefa", project: task.project || null, subject: `texto da tarefa ${ref}`, docHref: null,
    items: [item("tela", "Tela", "Tarefas"), ...(task.project ? [item("projeto", "Projeto", task.project)] : []), item("tarefa", "Tarefa", `${ref} ${task.title}`),
      item("alvo", "O que mexer", `só o texto desta tarefa (id ${task.id}), pelo PATCH /api/tasks/${task.id}; não execute a tarefa`)],
  };
}

/** Context of a project page. */
export function projectContext({ slug, name = null }) {
  return { origin: "projeto", project: slug, subject: name || slug, docHref: null,
    items: [item("tela", "Tela", "Portfólio"), item("projeto", "Projeto", slug)] };
}

const PLACEHOLDER = {
  documento: "Ex.: completar os objetivos com metas mensuráveis para o MVP",
  projeto: "Ex.: revisar o plano e criar as tarefas que faltam para o MVP",
  tarefa: "Ex.: resumir o texto e agrupar os itens por tela",
  sync: "Ex.: explicar o conflito e resolver",
  skill: "Ex.: encurtar os passos e deixar a descrição mais clara sobre quando usar",
};
export const placeholderFor = (context) => PLACEHOLDER[context.origin] || "Ex.: investigar e explicar o que está acontecendo";

/** Body of POST /api/tasks. `items` is the context the user kept. */
export function askTask({ context, items, agent, request }) {
  const req = String(request || "").trim();
  const title = cut(`${context.subject}: ${oneLine(req)}`, 120);
  const doc = items.some((i) => i.key === "caminho" || i.key === "documento");
  const body = [
    `# ${title}`, "",
    "**Contexto de onde o pedido foi feito:**", "", ...items.map((i) => `- ${i.label}: ${i.value}`), "",
    "**Pedido do Hil:**", "", req, "",
    "- [ ] Ler o que o contexto aponta",
    "- [ ] Fazer só o que o pedido diz",
    ...(doc ? ["- [ ] Manter o cabeçalho (front matter) e o estilo; `python3 zk build && python3 zk validate` sem erro"] : []),
    "- [ ] Commit (mensagem em inglês)",
  ].join("\n");
  return { scope: "projeto", project: context.project, title, body, status: "aberta", priority: "alta", assigned_to: agent };
}

/** { field: message } for what is wrong in the window. `when` is the value of a datetime-local input. */
export function validateAsk({ request, mode, when }, now = Date.now()) {
  const errors = {};
  if (String(request || "").trim().length < 5) errors.request = "Escreva o pedido (pelo menos 5 caracteres).";
  if (mode === "schedule") {
    const iso = localToIso(when);
    const t = iso ? Date.parse(iso) : NaN;
    if (!(t > now && t <= now + SCHEDULE_MAX_DAYS * 86_400_000)) errors.when = `Escolha data e hora no futuro (até ${SCHEDULE_MAX_DAYS} dias).`;
  }
  return errors;
}

/** Context of the skill editor: the agent works on one SKILL.md of the z-skills repo (the source of truth), commits and pushes. */
export function skillTextContext({ skill = null } = {}) {
  const rules = "Siga o formato das outras skills do z-skills (cabeçalho com name e description; corpo curto e só com o que o agente precisa), rode `python3 tests/validar_links.py`, faça commit e push na main. Nunca grave senha, chave ou dado pessoal.";
  return {
    origin: "skill", project: "z-skills", subject: skill ? `${skill.kind === "fluxo" ? "fluxo" : "skill"} ${skill.name}` : "nova skill", docHref: null,
    items: [item("tela", "Tela", "Agentes · Skills"), item("projeto", "Projeto", "z-skills"),
      ...(skill ? [item("arquivo", "Arquivo", `z-skills/${skill.id}`), item("alvo", "O que mexer", skill.kind === "fluxo"
        ? "só este fluxo: cabeçalho com titulo e quando, 2 a 15 passos numerados com (skills: ...), rode `python3 tests/validar_fluxos.py`, faça commit e push na main. Nunca grave senha, chave ou dado pessoal."
        : `só esta skill. ${rules}`)]
        : [item("alvo", "O que criar", `uma skill nova na categoria certa, com entrada no README.md e no CATALOGO.md. ${rules}`)])],
  };
}

/** Context of a sync conflict: the agent explains and resolves it on the PR branch, in a worktree, and never merges. */
export function syncConflictContext({ repo, project, conflict }) {
  return {
    origin: "sync", project, subject: `conflito de sincronia em ${repo}`, docHref: null,
    request: "Explique em português simples o que entrou em conflito (o que mudou no servidor e o que mudou no GitHub) e resolva.",
    items: [item("tela", "Tela", "Portfólio · GitHub"), item("repositorio", "Repositório", `/data/git/z-one/${repo}`),
      item("branch", "Branch do conflito", `${conflict.branch} (destino: ${conflict.base})`), item("pr", "PR", conflict.url),
      item("arquivos", "Arquivos em conflito", (conflict.files || []).join(", ") || "ver o git"),
      item("alvo", "Como resolver", `trabalhe em um git worktree da branch ${conflict.branch} em /tmp, nunca na pasta do repositório; faça git merge de origin/${conflict.base} (não use rebase), resolva, rode os testes, faça push na mesma branch e escreva a explicação no resultado. Não faça o merge do PR: o Hil confere e junta.`)],
  };
}
