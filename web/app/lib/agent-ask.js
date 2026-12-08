// "Pedir a um agente" (pure): turns a request about a document into a project task the agent can run.

export const ASK_AGENTS = [
  { value: "opencode", label: "OpenCode" }, { value: "codex", label: "Codex" }, { value: "claude", label: "Claude" },
  { value: "gemini", label: "Gemini" }, { value: "agy", label: "Antigravity" },
];

const oneLine = (s) => String(s || "").replace(/\s+/g, " ").trim();

/** Body of POST /api/tasks for a request about `meta` (and optionally one section). */
export function askTask({ project, meta, section = null, sectionTitle = null, request }) {
  const req = String(request || "").trim();
  const name = meta.title || meta.id || meta.path;
  let title = `Atualizar ${name}: ${oneLine(req)}`;
  if (title.length > 120) title = `${title.slice(0, 117)}...`;
  const where = section ? `seção “${sectionTitle || section}” (\`#${section}\`)` : "documento inteiro";
  const body = [
    `# ${title}`, "",
    `**Arquivo:** \`${meta.path}\`${meta.id ? ` (id \`${meta.id}\`)` : ""}, ${where}.`, "",
    "**Pedido do Hil:**", "", req, "",
    "- [ ] Ler o arquivo e o que ele cita",
    "- [ ] Fazer só o que o pedido diz, mantendo o cabeçalho (front matter) e o estilo",
    "- [ ] `python3 zk build && python3 zk validate` sem erro",
    "- [ ] Commit (mensagem em inglês)",
  ].join("\n");
  return { scope: "projeto", project, title, body, status: "aberta", priority: "alta" };
}
