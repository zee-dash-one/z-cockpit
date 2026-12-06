---
id: cockpit.api.erros
title: "API: códigos de erro e rotas planejadas"
summary: "Tabela de códigos de erro (400, 403, 404, 409, 422, 428, 503, 202), rotas planejadas e o relógio das rotinas. Leia ao interpretar um erro."
kind: reference
tags: [api, erros, planejado]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: códigos de erro e rotas planejadas

> **TL;DR:** Sem rotas ativas além do que a tabela cita; consulte também os erros em cada filho.

## Contexto

Códigos de erro comuns às rotas, o que ainda não existe e o comando do relógio das rotinas (sem rota HTTP). Faz parte da referência da API: índice em [api.md](../api.md).

## Erros

| Código | Quando |
| --- | --- |
| 400 | PATCH sem nenhum campo; `from-template` com campo além de `template_id` |
| 409 | job não está `requested` (aprovar/rejeitar de novo, expirado ou rejeitado) |
| 428 | `deploy`/`restart_service`: falta o `confirm_token` (a resposta traz o token) |
| 403 | escrita com o serviço em modo somente leitura (`COCKPIT_READONLY=1`) |
| 404 | projeto não encontrado |
| 503 | banco ocupado (travado por outra escrita) ao cadastrar, alterar ou remover alvo de rede |
| 422 | campo desconhecido ou valor fora da lista (inclui `collector` inválido em `/api/sync`) |
| 202 | `POST /api/sync`: pedido gravado, ainda não executado |

## Planejado (ainda não existe)

Estas rotas são decisões tomadas, mas não estão implementadas. Não dependem de nada além de autenticação e do que está na tarefa correspondente.

| Rota | Para que | Tarefa |
| --- | --- | --- |
| `GET /api/projects/{slug}/decisions` | decisões (ADR) do projeto | 08 |
| `GET /api/alerts`, `PATCH /api/alerts/{id}` | alertas do sininho (fase 2 do plano 09: reconhecer, dispensar) | 09 |

Ver [arquitetura.md](../arquitetura.md) para os componentes e [modelo-dados.md](../modelo-dados.md) para as tabelas.

### Relógio das rotinas (linha de comando, sem rota HTTP)

`python -m server.routines --tick` (substitui `python -m server.task_cron`). Uma volta; imprime JSON
`{"fired": [ids de disparo], "skipped": n, "failed": n, "reconciled": n, "busy": bool, "elapsed_ms": n}`.
A ação `despachar_tarefas` mantém as regras do antigo cron de tarefas (seleção, permissão, tier, 24 h, 3 falhas do
agente), agora com `requested_by = "rotina:<nome da rotina>"`, `task_events.actor` igual e `source = "rotina"`;
o resultado compacto (`created`, `skipped_by_reason`, `paused_agents`, `stopped`) fica em `routine_runs.result_json`. Regras e
auditoria em `.docs/seguranca.md` (Rotinas e portão).
