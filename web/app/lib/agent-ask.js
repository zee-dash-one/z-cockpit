// "Pedir a um agente" (pure): the context of where it was opened, and the project task that carries the request.
// A new place that can ask only needs a *Context() function here.
import { localToIso } from "./forms.js";

export const ASK_AGENTS = [
  { value: "opencode", label: "OpenCode" }, { value: "malice", label: "MALICE" }, { value: "grok", label: "Grok Build" }, { value: "codex", label: "Codex" },
  { value: "claude", label: "Claude" }, { value: "gemini", label: "Gemini" }, { value: "agy", label: "Antigravity" },
];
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
