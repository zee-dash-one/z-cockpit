# 08 — Cérebro de tarefas e decisões

**Objetivo:** o cockpit vira a fonte única das tarefas dos projetos e a consulta obrigatória dos agentes antes de implementar.

**Desenho:** [.docs/cerebro.md](../.docs/cerebro.md). Decisões de 01/12/2026 registradas lá.

**Depende de:** tarefa 01 (API e banco no ar).

## Passos

- [x] Escopo de tarefas: `servidor` (genérica) e `projeto` (dentro do projeto), na mesma tabela `tasks`.
- [ ] Modelo: tabelas `agents`, `agent_grants` (por projeto ou global), `tasks`, `task_events`. Decisões/ADRs já existem em `decisions`.
- [x] Modelo de memória de mudanças: `project_changes` e `project_memory_summaries` (ver `.docs/cerebro.md`).
- [ ] Regra de registro de mudança no `AGENTS.md` de cada projeto (gatilho: merge na main, push, homol, prod).
- [x] Resumo rolante acima de 30 registros (decidido: 30 completos, resumo pelo agente que concluiu).
- [x] Tabela `project_docs` para PRDs (preservados no cockpit; `.docs/` dos repos são auxiliares).
- [ ] Aprovação, projeto a projeto, da regra do cérebro no `AGENTS.md`.
- [x] Endpoints de tarefas: listar, ler, criar, editar, propor e aprovar (`.docs/api.md`).
- [x] Memória de mudanças: registrar, ler e resumir acima de 30 (`/api/projects/{slug}/changes`).
- [x] PRDs e especificações com versão e vigente única (`/api/projects/{slug}/docs`).
- [x] Contexto do agente (`GET /api/agent/context`), com permissões informadas.
- [x] Concessão com escopo (`projetos` ou `servidor`) e ações (`criar`, `concluir`, `editar`).
- [x] `project_access` preenchido pelas pastas de `/data/git/z-one` (`server/seed_access.py`).
- [x] Cadastro de agentes (token gerado uma vez, só o hash no banco) e concessões (`/api/agents`, `/api/grants`).
- [x] Autenticação por token de agente (`Bearer zc_`), login humano plugável (`local`/`stub`/`oidc`) e aplicação das concessões nas rotas de escrita (`server/auth/`, tabela em `.docs/seguranca.md`). Falta o deploy (nginx, usuário `hil`) e trocar o padrão `default_grants`.
- [ ] Tela de tarefas por projeto e de concessões de agentes.
- [ ] Padrão de tarefa fixado (ver `.docs/cerebro.md`).
- [x] Importador dos `.todo/` com normalização. Dry-run e gravação (9 tarefas importadas em 01/12/2026).
- [ ] Hil confirma a lista de obsoletas antes de apagar.
- [ ] Apagar obsoletas do banco e dos `.todo/`, um commit por projeto.
- [ ] Trocar `.todo/` por link, projeto a projeto, com aprovação.
- [ ] Regra no `AGENTS.md` de cada projeto.

## Pendências de decisão

- Concessão de tarefas de servidor: separada ou incluída em "todos os projetos"? (pendente)
- Glossário: `.docs/glossario.md`, para as regras dos agentes citarem (pendente: regras por agente, escritas pelo Hil)

## Verificação

- [x] agente sem concessão recebe recusa de escrita (`tests/red/test_auth_attack.py`; sem `criar` só propõe)
- [x] agente com concessão por projeto não escreve em outro projeto (`test_grant_for_project_a_cannot_write_project_b`)
- [ ] dry-run da importação mostra contagem por projeto e por status antes de gravar
- [ ] nenhum `.todo/` é apagado sem confirmação registrada
