---
id: cockpit.api.jobs
title: "API: jobs e aprovações"
summary: "Criação de jobs (produtor e modelos fixos), ações fixas do relatório, leitura, aprovação e rejeição pelo `hil`. Leia ao criar ou aprovar job."
kind: reference
tags: [api, jobs, aprovacao, runner]
parent: cockpit.api
status: stable
updated: 2026-12-18
---

# API: jobs e aprovações

> **TL;DR:** Rotas: `POST /api/jobs` (produtor), `GET /api/job-templates`, `POST /api/jobs/from-template`, `GET /api/jobs`, `GET /api/jobs/{id}`, `POST /api/jobs/{id}/actions/{action_id}`, `approve`, `reject`.

## Contexto

Nenhuma rota executa comando: o runner executa só jobs `approved`. Aprovar e rejeitar é só do humano `hil` autenticado. Faz parte da referência da API: índice em [api.md](../api.md).

## Jobs e aprovações (tarefa 03; no ar depois do deploy)

Todo job `run_agent` traz `task_ref` (`projeto#código`, lido do `task_id` do payload) e `task_url` (abre a tarefa na tela). A tela e o runner usam esse campo; o resumo ("Tarefa x#y → agente") é só o plano B para job antigo. A lista de PRDs (`prds`) também traz `url` de cada documento.

Nenhuma rota executa comando. O runner (`python -m server.runner --once`, timer de 1 min) executa só jobs `approved`,
respeitando a concorrência global das rotinas (padrão: 1 `run_agent` e 2 scripts `running` ao mesmo tempo, e nunca
dois jobs do mesmo agente; o resto espera `approved`). Job criado por rotina guarda o disparo em `jobs.routine_run_id`.
`kind` fechado: `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (este só nasce e só é decidido pela gestão de docs, [conhecimento.md](conhecimento.md#gestão-dos-docs-fase-2); aqui `POST /api/jobs` com ele dá 422 e approve/reject dão 409; o runner genérico não o executa). Estados: `requested → approved → running → done|failed`,
mais `rejected` e `expired` (requested há mais de 24h; aplicado na leitura e no runner).

### `POST /api/jobs` (produtor)

`Authorization: Bearer <token de produtor>` (arquivo `COCKPIT_PRODUCER_TOKEN_FILE`). Corpo
`{"kind", "payload", "summary"?}`, tudo com campos extras proibidos. Payload por kind:
`run_agent` = `{agent: claude|codex|gemini|opencode|agy, tier: light|heavy, prompt (1..4000, sem NUL), project?, task_id?, cwd_project?}`
(`task_id` precisa existir; `cwd_project` precisa ser igual a `project`; os dois só aparecem no payload quando enviados);
`deploy|restart_service|backup` = `{target}` com o alvo na allowlist do servidor (`COCKPIT_JOB_TARGETS_FILE`).
No `deploy`, `commit` (sha hex minúsculo de 7 a 40) é opcional e só é aceito quando o alvo, na forma objeto, declara
`"revision": true`; o script recebe o commit como último argumento. Alvo antigo (só o caminho do script) continua aceitando
só `{target}`.
Respostas: 201 com o job; 401 token ausente/errado; 503 token não configurado (falha fechada); 422 kind/payload/projeto
inválido (a resposta nunca ecoa o payload); 413 corpo acima de 2 MB; 429 fila com 200 `requested`.
`requested_by` vira `producer` ou `producer:<X-Actor>` (token de produtor), ou `agent:<slug>` quando o token é de um agente com `criar` em `servidor` (sem a concessão: 403).

### `GET /api/job-templates` · `POST /api/jobs/from-template`

Modelos fixos do servidor (`server/job_templates.py`), com `available` (alvo na allowlist) e `needs_double_confirm`.
`from-template` aceita **somente** `{"template_id": "..."}`: qualquer outro campo ou formato dá **400**; modelo
desconhecido 404; modelo sem alvo na allowlist 422. O job criado fica `requested`.

### `GET /api/jobs?state=&limit=` · `GET /api/jobs/{id}`

`state` fora da lista dá 422. A leitura expira os jobs vencidos antes de responder. Nunca devolve `confirm_hash`.

`wait_reason`: nos jobs `run_agent` em `requested` ou `approved`, o motivo por escrito de ainda não estarem rodando (aguardando aprovação,
agendada, o mesmo agente já está noutra tarefa, o mesmo projeto já tem um agente trabalhando, sem vaga pelo limite global, ou "nada a segura: entra
no próximo disparo"). É a mesma regra do `claim` do runner (`runner.wait_reason`); a tela o mostra no sino, na fila e no aviso da execução.
Nos demais jobs é `null`.

### `POST /api/jobs/{id}/approve` · `POST /api/jobs/{id}/reject` (escrita)

Só o humano `hil` autenticado (sessão); agente, outro usuário ou token de produtor dão 403/401. Transição atômica:
decidir de novo, aprovar rejeitado ou expirado dá **409**. `deploy` e `restart_service`: o 1º approve devolve
**428** com `confirm_token` (uso único, 5 min, guardado só como sha256); o 2º approve manda
`{"confirm_token": "..."}`. Token errado, de outro job, usado ou vencido dá 403; pedir de novo gera outro e invalida o anterior.

### `POST /api/jobs/{id}/actions/{action_id}` (escrita)

Ações fixas propostas no relatório de uma execução `run_agent` (`server/delivery_actions.py`), derivadas pelo servidor
dos commits desde `started_at` e dos arquivos que eles tocaram, **nunca** do texto do relatório: `publish_front`
(`deploy` no alvo `z-cockpit-front`, muda `web/`), `install_cockpit` (`deploy` no alvo `z-cockpit`, muda backend e a
cópia instalada difere) e `restart_cockpit` (`restart_service` no alvo `z-cockpit`, muda backend e a cópia instalada
já corresponde). `report.actions` traz `id`, `label`, `kind`, `target`, `commit`/`commit_short`, `effect`, `steps`,
`available`, `reason` e `job_id`; a leitura (`GET /api/jobs/{id}` e `GET /api/tasks/{id}/reports`) reavalia
`available`/`reason` pela allowlist atual e acrescenta `job_state`, `job_error`, `job_ended_at` e `job_exit_code` do
job da ação.

O POST recebe só o id da ação no caminho (o cliente não escolhe comando, alvo nem commit) e é exclusivo do humano
`hil` com sessão: 401/403 fora dele. Revalida a definição fixa, a allowlist e o commit, cria o job `requested` com
`requested_by=hil`; aprovar segue o fluxo normal (`/approve`, confirmação dupla em `deploy`/`restart_service`). 201
com o job; 404 job/ação inexistente; 422 alvo fora da allowlist, alvo sem `revision: true` ou commit inválido; 409 se
a ação já aponta para job `requested`/`approved`/`running`/`done` (duplicata); 429 fila cheia. Depois de falha
(`failed`/`rejected`/`expired`), a mesma ação pode ser pedida de novo.
