---
id: cockpit.api.coleta
title: "API: collection, sync and RAG rules"
summary: "Collection request (`/api/sync`), queue status (`/api/collect/status`) and summary of the RAG rules. Read when requesting collection or interpreting a signal."
kind: reference
tags: [api, coleta, sync, rag]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: collection, sync and RAG rules

> **TL;DR:** Routes: `POST /api/sync` (202), `GET /api/collect/status`.

## Context

The collectors run outside the API; the API only requests and shows. Includes the summary of the signal rules (complete in [visoes.md](../visoes.md)). Part of the API reference: index in [api.md](../api.md).

## Collection

The collectors run outside the API (`python -m server.collect`, via `z-cockpit-collect.timer`). The API only requests and shows.

### `POST /api/sync` (write)

Optional body: `{ "collector": "all" | "git" | "http" | "tls" | "docker" | "todo" | "adr" | "quotas" | "backups" | "notificacoes" | "infra" | "knowledge" | "rede" | "trafego" | "vault" | "ninerouter" }` (default `all`). **Only writes a row to `collect_requests`; runs nothing.** Responds **202** with `{ "id", "collector", "state": "requested", "deduped" }`. If an identical request already exists in `requested`, returns its id with `deduped: true` (the screen does not fill the queue). A name outside the list or an extra field produces **422**. Requires any authenticated principal. The timer claims the request (`requested`, `running`, then `done` or `failed` with the error) on the next cycle; a request `running` for more than 15 min is marked `failed`.

### `GET /api/collect/status`

```json
{ "sampled_at": "…", "pending_requests": 1, "oldest_pending_age_s": 42,
  "collectors": [ { "name": "git", "state": "ok", "interval_s": 300, "age_s": 61,
                    "last_ok_at": "…", "last_run_at": "…", "items": 18, "error": null } ] }
```

`state`: `ok` (last run ok within 3x the interval), `stale` (no ok run for more than 3x the interval; `age_s` shows the age), `failed` (the last run failed or the resource is `unavailable`; `error` says why) and `unknown` (never ran). Only `ok` counts as data; the others become `unknown` in the RAG and never appear as green. In an ok run, `error` carries the warnings (for example a rejected URL).

### RAG rules (summary; complete in [visoes.md](../visoes.md))

- Uptime: red only with 3 consecutive failures on a production link; 1 or 2 failures, yellow.
- Commit: green <7 days, yellow 7 to 14, red >14. Certificate: >14 green, 7 to 14 yellow, <7 red. Backup (service with the project name): <3 days green, 3 to 7 yellow, >7 red. Quota: <70% green, 70 to 90% yellow, >90% red; the quota belongs to the server and counts toward the Operação (Operation) of active projects.
- A signal without data is `unknown`: it does not push the RAG to red, appears in `rag_detail.reason` ("sem dado: ...", meaning no data) and an Operação without any known signal is `unknown`, not green.
- Next action defined: green; empty in an active project: red; empty in the others: yellow.
