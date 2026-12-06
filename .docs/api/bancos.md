---
id: cockpit.api.bancos
title: "API: monitored SQLite databases"
summary: "Registration, reading, history and check requests for the monitored SQLite databases. Read when changing `/api/databases`."
kind: reference
tags: [api, bancos, sqlite, coleta]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: monitored SQLite databases

> **TL;DR:** Routes: `GET /api/databases`, `GET /api/databases/{id}`, `POST /api/databases`, `DELETE /api/databases/{id}`, `POST /api/databases/{id}/check`.

## Context

Only the table reading routes open a project database; the sqlite collector (15 min) reads. Design in [bancos.md](../bancos.md). Part of the API reference: index in [api.md](../api.md).

## SQLite databases (task 06)

See [bancos.md](../bancos.md). Only the `/tables` routes open a project database (read, owner only); no handler runs a command or scans the disk; the `sqlite` collector (15 min) is a separate process and only reads.

### `GET /api/databases`

`{sampled_at, count, worst_id, databases: [...]}`. Each database: `id`, `label`, `engine`, `scope`, `role`, `critical`, `budget_mb`, `path`, `project` (slug or null), `monitored`, `level` (green|yellow|red|unknown), `reason`, `stats` (last `db_stats`: sizes, `total_bytes`, `budget_pct`, pages, `freelist_count`, `journal_mode`, truncated `schema_hash`, `last_write_at`, `open_ms`, `ok`, `error`) and `quick_check` (`ts`, `ok`, `ms`, `msg`; `ok` null = "não verificado" (not verified)). An engine that is not SQLite comes with `monitored=false` and `reason="não monitorado"` (not monitored). `sqlite` collector stale or never run: `unknown`, never green.

### `GET /api/databases/{id}`

The same item, plus `history` (last 48 samples, from oldest to newest) and `growth_24h` (`bytes`, `pct`, `span_s`; null if there are no two good samples in an interval of 1 to 24 h). Nonexistent: 404.

### `POST /api/databases` (write, only the human owner) · `DELETE /api/databases/{id}` (same)

POST body: `{path, engine="sqlite", label, project (slug), scope="local", role, critical=false, budget_mb}`; an extra field or a value outside the list: 422. For `sqlite` the path must be absolute, without NUL or `..`, without control characters, a regular file (not FIFO, not symlink) with the `SQLite format 3\0` header at the time of registration (empty file, text, directory: 422). Other engines have no path and require `label`. Duplicate (same normalized path): **409**; nonexistent project: 404. DELETE only removes from the registry (cascade into `db_stats`); the file is not touched. Agent (even with all grants): 403; without a session: 401.

### `POST /api/databases/{id}/check` (write, 202)

Only writes to `collect_requests` (`collector='sqlite'`, `database_id`). Deduplicates a request still `requested` for the same database (`deduped: true`). Permission: `editar` on the database's project; without a project, only the human owner. A database that is not SQLite: 422; nonexistent: 404. The runner measures only that database, forces the `quick_check` (except above `skip_check_above_mb`) and it does not count as a collector run.

### `GET /api/databases/{id}/tables` and `.../tables/{tabela}` (owner only)

Lists the tables and reads rows: `limit` (1 to 500, default 50), `offset`, `sort` (column name), `dir` (`asc`/`desc`), `q` (text in any column). Response: `columns`, `masked`, `rows`, `total`. Rules in [bancos.md](../bancos.md#reading-data-from-the-screen-2026-12-11).

### Other endpoints

`GET /api/infra` gains `databases`: `{count, counts{green,yellow,red,unknown}, unmonitored, total_bytes, worst[5]}`. `GET /api/today` gains `database_alerts` (critical database in red) and one line in `warnings` per alert. The project RAG gains the `db.health` signal in Operação (Operation) (the project's worst SQLite database; the reason cites the database). `POST /api/sync` still rejects `collector: "sqlite"`.
