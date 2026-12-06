---
id: cockpit.design.plano.tarefas-quotas
title: "Plano UI v2: atribuir tarefas a agentes e OpenCode em Quotas"
summary: "Frentes C e D: o que a API oferece, atribuição como dado (3a) e despacho no servidor (3b), UX do botão Atribuir, pesquisa de limites do OpenCode e o coletor lido do opencode.db. Leia ao mexer nisso."
kind: plan
tags: [design, tarefas, opencode, quotas]
parent: cockpit.design.plano
status: stable
updated: 2026-12-06
---

# Plano UI v2: atribuir tarefas a agentes e OpenCode em Quotas

## Contexto

Frentes C e D do plano: atribuição de tarefas em duas fases (3a atribuição como dado, sem execução; 3b despacho com prompt montado pelo servidor, só com o "sim" do Hil) e a aba Quotas com OpenCode (pesquisa na tarefa 34, coletor na 35, lido como `melchior` pelo retrato do host). Regras de segurança do despacho continuam em [seguranca.md](../seguranca.md).

## 4. Atribuir tarefas a agentes (C)

### O que a API oferece hoje

`POST/PATCH /api/tasks` (com concessões), `GET /api/agent/context?project=` (tarefas do projeto para o agente), `GET /api/job-templates`, `POST /api/jobs/from-template` (só `{template_id}`), aprovação `POST /api/jobs/{id}/approve` (só humano `hil`, 428 + `confirm_token` nos tipos de confirmação dupla), runner executando `run_agent` aprovados.

### O que falta

1. **Responsável da tarefa** (`assigned_to`). Sem isso não há "atribuir".
2. **Execução ligada à tarefa e ao projeto**: modelo de job parametrizado por tarefa, prompt montado **pelo servidor**, diretório de trabalho do projeto no runner.

### Decisão: duas fases

- **3a, atribuição como dado (sem execução; sem mudar regra de segurança).** Coluna `tasks.assigned_to` (texto, nulo = ninguém), validada no servidor contra a união de `jobs_core.AGENTS` e `agents.slug` ativos. Muda por `PATCH /api/tasks/{id}` (exige `editar` no escopo; o Hil sempre pode) e entra em `POST /api/tasks`. Aparece em `GET /api/tasks` (filtro `assigned_to=`) e em `GET /api/agent/context` (lista "atribuídas a você" quando o pedido vem com token de agente). Tarefas 30 e 31.
- **3b, despacho (executa; exige o "sim" do Hil).** `POST /api/tasks/{id}/dispatch` com corpo **só** `{agent, tier}` (valores de listas fechadas), **só humano `hil`**. O servidor monta o prompt de um texto fixo + referência da tarefa (`<projeto>/<código>`, título; o corpo é lido pelo agente via `agent/context`), cria job `run_agent` em `requested` (a aprovação continua obrigatória) com `payload.task_id` e `payload.cwd_project`. O runner resolve `cwd = /data/git/z-one/<slug>` (realpath dentro da base, diretório existente) e grava `agent_runs.task`. Isso **amplia** a regra "a UI só cria job escolhendo o id de um modelo fixo" de `AGENTS.md` (a UI passa a escolher id de tarefa + agente; continua sem enviar texto). Por isso a tarefa 32 **só começa com o "sim" explícito do Hil** e a alteração do `AGENTS.md` é dele.

### UX

- **Atalho inline**: botão "Atribuir" na linha da tarefa (Tarefas, aba Tarefas do projeto, detalhe do agente) abre um menu (`<details>` nativo com botões) com os agentes; o último usado vem primeiro (`sessionStorage`). Um clique grava (`PATCH`). Sem confirmação: não executa nada e desfaz com outro clique ("Ninguém").
- **Modal curto** "Atribuir tarefa" no cartão do projeto e no cartão do agente: projeto (ou agente) já preenchido; escolher **tarefa aberta** existente ou **nova a partir de modelo** (texto do cliente: "Revisar segurança (somente leitura)", "Corrigir testes falhando", "Atualizar documentação", "Triagem das tarefas abertas", "Em branco"); agente; Salvar. Modelos de **texto de tarefa** ficam no cliente (`lib/task-templates.js`): são dado, como qualquer tarefa criada pela UI, não payload de job.
- **Execução (3b)**: no mesmo modal, caixa "Também pedir execução agora" (desmarcada por padrão). Marcada, depois de salvar chama `dispatch`; o job cai na fila `#/agentes/fila` com o selo "aguarda aprovação". A aprovação continua na fila, com o diálogo de confirmação já existente. Nunca há "executar sem aprovar".
- **Segurança**: agente com token pode mudar `assigned_to` se tiver `editar`; **não** pode despachar. Toda atribuição e despacho gravam `events` com ator.

## 5. OpenCode na aba Quotas (D)

### Pesquisa (tarefa 34)

Levantar, com fonte e data: modelos grátis atuais do Zen e do Go, limites publicados (diário, mensal, por minuto) ou a ausência deles, formato do erro de limite (`FreeUsageLimitError`, `provider.free-limit`, `retryAfterMs`), se existe API de uso/saldo por conta, e a política de "só aceita pedidos do próprio OpenCode". Resultado em `.docs/opencode-quotas.md`.

### Coletor (tarefa 35)

- **Fonte**: o `opencode.db` local, **lido como `melchior` pelo retrato do host** (padrão do `deploy/bin/host-snapshot.sh`), nunca pelo `zcockpit`. Um script fixo (`deploy/bin/opencode-usage.py`, Python `-I`, só stdlib) abre o banco em `mode=ro` com `PRAGMA query_only=ON` e faz **uma consulta só**, que toca apenas `session_message`, com colunas explícitas via `json_extract` (`time_created`, `model.providerID`, `model.id`, `tokens.*`, `cost`, `error.type`, `error.retryAfterMs`). Nunca lê `account`, `credential`, conteúdo, título, diretório nem ids de sessão.
- **Saída**: `/opt/data/z-cockpit/host/opencode-usage.json` (agregado, `v: 1`): por janela (`daily`, `weekly`, `monthly`, fuso local) `requests`, `tokens_in`, `tokens_out`, `free_requests`, `paid_requests`, `free_limit_hits`, `last_free_limit_at`, `retry_after_ms_max`, `cost_usd`, e `top_models` (até 5: provedor, id validado por regex, pedidos). Grátis = id terminado em `-free` nos provedores `opencode`/`opencode-go`.
- **Coletor**: `server/collectors/quotas.py` ganha a terceira fonte "opencode-usage" (validação estrita, valores fora de faixa viram aviso, formato estranho invalida o arquivo). Grava `opencode:requests` e `opencode:tokens` em `daily|weekly|monthly` com `lim = 999999999` (**sem limite publicado**: o front mostra "sem limite") e `opencode:free_hits` em `daily`. Com o retrato fresco (< 15 min), as linhas `opencode:*` do `agent-control` são ignoradas (o banco local vê todo o uso; o `agent-control` só o que passou pelo fallback); sem retrato, valem as do `agent-control`. 1m/30m do `rate-limiter` continuam.
- **Front (tarefa 36)**: métrica `free_hits` com nome "Limite grátis atingido", em número (nunca meter); maior que zero no dia = glifo de alerta e "espere N min" a partir de `retry_after_ms_max`. Alias de busca "zen", "go", "free", "gratis" para `opencode`.
- **Faixa**: não há teto, então nada de cor por percentual. Um teto configurável pelo usuário (ex.: pedidos/dia) fica como decisão aberta do Hil; nunca fixo no código.
