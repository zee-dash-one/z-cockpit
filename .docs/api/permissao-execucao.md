---
id: cockpit.api.permissao-execucao
title: "API: permissão de execução por agente"
summary: "Permissão de execução (run-grant) do agente: tiers, repositórios, limite diário, validade, revogação e a avaliação ao criar job de despacho. Leia ao mexer em aprovação automática."
kind: reference
tags: [api, agentes, permissoes, jobs, despacho]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: permissão de execução por agente

> **TL;DR:** Rotas: `GET`, `PUT` e `DELETE /api/agents/{agent}/run-grant`. A avaliação ocorre na mesma transação do INSERT do job.

## Contexto

A permissão que antecipa a aprovação de jobs de um agente, definida só pelo `hil` com sessão local, e como o servidor a avalia. Faz parte da referência da API: índice em [api.md](../api.md).

## Permissão de execução por agente (tarefa 40)

Tabela `agent_run_grants` (separada de `agent_grants`, que é a concessão de escrita de tarefas). Uma permissão
ativa por agente da lista de execução (`claude`, `codex`, `gemini`, `opencode`, `agy`); outro slug dá **404**.
Padrão de agente sem permissão: **não roda sozinho** (todo job espera o Hil).

### `GET /api/agents/{agent}/run-grant?history=true`

`{"agent", "grant": {...} | null, "default", "used_today", "history": [...]}`. `grant` traz `id`, `auto_run`,
`tiers`, `repos`, `daily_limit`, `expires_at`, `allow_sensitive`, `granted_by`, `granted_at`, `revoked_at`,
`revoked_by`. `used_today` = jobs pré-aprovados do agente desde 00:00 UTC. Leitura segue `COCKPIT_AUTH_READS`.

### `PUT /api/agents/{agent}/run-grant` (escrita, só o humano `hil` com sessão `local` própria)

```json
{ "auto_run": true, "tiers": ["light"], "repos": ["z-cockpit"], "daily_limit": 5,
  "expires_at": "2026-12-31T23:59:00Z", "allow_sensitive": false }
```

- Todos os campos são **obrigatórios e explícitos**, menos `allow_sensitive` (padrão `false`). `null` = sem limite:
  `tiers` null = qualquer tier; `repos` null = qualquer projeto sob `COCKPIT_REPOS_BASE` (e tarefas de servidor);
  `daily_limit` null = sem limite por dia; `expires_at` null = até revogar. Liberdade total = tudo `null`.
- Lista vazia não vale (use `null`); `daily_limit` ≥ 1 (para bloquear, `auto_run: false`); `expires_at` ISO 8601
  **com fuso** e no futuro (gravado em UTC); `repos` precisa ser slug válido de projeto existente.
- Trocar = revoga a permissão ativa (rejeitando jobs pré-aprovados ainda não iniciados) e grava outra; o
  histórico fica. Gera evento com o resumo da permissão.
- Erros: **401** sem sessão; **403** token de agente, outro usuário, modo `stub` ou sessão emprestada
  (`grant-session`); **404** agente fora da lista; **413** corpo acima de 16 KB; **422** campo extra, campo
  faltando, tipo errado ou JSON inválido, com `detail = [{"field", "message"}]` em português.

### `DELETE /api/agents/{agent}/run-grant` (escrita, mesmas regras)

Revoga com efeito imediato: os jobs `approved` por essa permissão que ainda não começaram viram `rejected`
(resposta traz `jobs_rejected`). Sem permissão vigente: **404**. `DELETE /api/agents/{slug}` (revogar o agente)
também revoga a permissão de execução.

### Avaliação (na criação do job de despacho)

Na mesma transação `BEGIN IMMEDIATE` do INSERT (o limite diário não estoura com pedidos simultâneos). O job nasce
`approved` só se **tudo** vale: permissão ativa com `auto_run`, não vencida; agente não revogado em `agents`;
tier na lista (ou `null`); projeto na lista (ou `null`; tarefa de servidor só com `repos` null); pasta
`<base>/<slug>` existe e fica dentro da base; tarefa não sensível (título, corpo ou slug com segurança, security,
deploy, cofre, vault, segredo, secret, senha, password, token, credencial), salvo `allow_sensitive`; uso do dia
abaixo de `daily_limit`. Qualquer falha: `requested`, esperando o Hil. O runner revalida o `cwd` ao executar.
