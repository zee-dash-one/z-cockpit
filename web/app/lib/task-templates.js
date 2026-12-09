// Fixed task text templates (client side). The text is task DATA, like any task created in the UI: never a job payload.
// Each entry: { id, title, body }. "blank" has no text, the user types the title.

export const TASK_TEMPLATES = [
  { id: "seguranca", title: "Revisar segurança (somente leitura)", body: "# Revisar segurança (somente leitura)\n\n**Objetivo:** apontar riscos de segurança do projeto sem alterar nenhum arquivo.\n\n- [ ] Procurar segredos, tokens e senhas no código e na configuração\n- [ ] Revisar entradas de usuário, autenticação e permissões\n- [ ] Listar dependências com vulnerabilidade conhecida\n- [ ] Registrar os achados por gravidade, sem corrigir nada" },
  { id: "testes", title: "Corrigir testes falhando", body: "# Corrigir testes falhando\n\n**Objetivo:** deixar a suíte de testes do projeto verde.\n\n- [ ] Rodar a suíte e listar as falhas\n- [ ] Achar a causa de cada falha\n- [ ] Corrigir o código (ou o teste, se ele estiver errado) e rodar de novo\n- [ ] Registrar o que mudou" },
  { id: "docs", title: "Atualizar documentação", body: "# Atualizar documentação\n\n**Objetivo:** a documentação reflete o que o projeto faz hoje.\n\n- [ ] Comparar README e docs com o código atual\n- [ ] Corrigir o que está desatualizado\n- [ ] Registrar o que mudou" },
  { id: "triagem", title: "Triagem das tarefas abertas", body: "# Triagem das tarefas abertas\n\n**Objetivo:** pôr ordem na lista de tarefas abertas do projeto.\n\n- [ ] Ler as tarefas abertas\n- [ ] Apontar duplicadas, obsoletas e bloqueadas\n- [ ] Sugerir a prioridade de cada uma (sem mudar nada sozinho)" },
  { id: "branco", title: "", body: "" },
];

export const TEMPLATE_LABEL = { branco: "Em branco" };
export const templateLabel = (t) => TEMPLATE_LABEL[t.id] || t.title;
export const templateById = (id) => TASK_TEMPLATES.find((t) => t.id === id) || null;
