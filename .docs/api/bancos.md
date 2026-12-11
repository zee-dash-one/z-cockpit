---
id: cockpit.api.bancos
title: "API: bancos SQLite monitorados"
summary: "Cadastro, leitura, histórico e pedido de checagem dos bancos SQLite monitorados. Leia ao mexer em `/api/databases`."
kind: reference
tags: [api, bancos, sqlite, coleta]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: bancos SQLite monitorados

> **TL;DR:** Rotas: `GET /api/databases`, `GET /api/databases/{id}`, `POST /api/databases`, `DELETE /api/databases/{id}`, `POST /api/databases/{id}/check`.

## Contexto

Só as rotas de leitura de tabelas abrem banco de projeto; o coletor sqlite (15 min) lê. Desenho em [bancos.md](../bancos.md). Faz parte da referência da API: índice em [api.md](../api.md).

## Bancos SQLite (tarefa 06)

Ver [bancos.md](../bancos.md). Só as rotas `/tables` abrem banco de projeto (leitura, só o dono); nenhum handler executa comando ou varre disco; o coletor `sqlite` (15 min) é um processo separado e só lê.

### `GET /api/databases`

`{sampled_at, count, worst_id, databases: [...]}`. Cada banco: `id`, `label`, `engine`, `scope`, `role`, `critical`, `budget_mb`, `path`, `project` (slug ou null), `monitored`, `level` (green|yellow|red|unknown), `reason`, `stats` (último `db_stats`: tamanhos, `total_bytes`, `budget_pct`, páginas, `freelist_count`, `journal_mode`, `schema_hash` truncado, `last_write_at`, `open_ms`, `ok`, `error`) e `quick_check` (`ts`, `ok`, `ms`, `msg`; `ok` null = "não verificado"). Motor que não é SQLite vem com `monitored=false` e `reason="não monitorado"`. Coletor `sqlite` stale ou nunca executado: `unknown`, nunca verde.

### `GET /api/databases/{id}`

O mesmo item, mais `history` (últimas 48 amostras, da mais antiga à mais nova) e `growth_24h` (`bytes`, `pct`, `span_s`; null se não há duas amostras boas num intervalo de 1 a 24 h). Inexistente: 404.

### `POST /api/databases` (escrita, só o dono humano) · `DELETE /api/databases/{id}` (idem)

Corpo do POST: `{path, engine="sqlite", label, project (slug), scope="local", role, critical=false, budget_mb}`; campo extra ou valor fora da lista: 422. Para `sqlite` o caminho precisa ser absoluto, sem NUL nem `..`, sem controle, arquivo regular (não FIFO, não symlink) com o cabeçalho `SQLite format 3\0` no momento do registro (arquivo vazio, texto, diretório: 422). Outros motores não têm caminho e exigem `label`. Duplicado (mesmo caminho normalizado): **409**; projeto inexistente: 404. O DELETE só remove do registro (cascata em `db_stats`); o arquivo não é tocado. Agente (mesmo com todas as concessões): 403; sem sessão: 401.

### `POST /api/databases/{id}/check` (escrita, 202)

Só grava `collect_requests` (`collector='sqlite'`, `database_id`). Deduplica pedido ainda `requested` do mesmo banco (`deduped: true`). Permissão: `editar` no projeto do banco; sem projeto, só o dono humano. Banco que não é SQLite: 422; inexistente: 404. O executor mede só esse banco, força o `quick_check` (salvo acima de `skip_check_above_mb`) e não conta como execução do coletor.

### `GET /api/databases/{id}/tables` e `.../tables/{tabela}` (só o dono)

Lista as tabelas e lê linhas: `limit` (1 a 500, padrão 50), `offset`, `sort` (nome de coluna), `dir` (`asc`/`desc`), `q` (texto em qualquer coluna). Resposta: `columns`, `masked`, `rows`, `total`. Regras em [bancos.md](../bancos.md#leitura-de-dados-pela-tela-11122026).

### Outros endpoints

`GET /api/infra` ganha `databases`: `{count, counts{green,yellow,red,unknown}, unmonitored, total_bytes, worst[5]}`. `GET /api/today` ganha `database_alerts` (banco crítico em vermelho) e uma linha em `warnings` por alerta. O RAG do projeto ganha o sinal `db.health` na Operação (o pior banco SQLite do projeto; o motivo cita o banco). `POST /api/sync` continua recusando `collector: "sqlite"`.
