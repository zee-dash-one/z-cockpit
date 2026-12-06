---
id: cockpit.api.projetos
title: "API: basic reads, projects, changes and PRDs"
summary: "Health, Today, project list, layout, change log and versioned PRDs/specifications. Read when consuming project data."
kind: reference
tags: [api, projetos, hoje, mudancas, prds]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: basic reads, projects, changes and PRDs

> **TL;DR:** Routes: `GET /api/health`, `/api/today`, `/api/projects`, `/api/settings/today_layout`, `/api/projects/{slug}/changes` (GET, POST, summaries) and `/api/projects/{slug}/docs` (GET, POST, PATCH).

## Context

Basic read routes (health, today, projects, layout) and per-project ones: change log and PRD/spec documents. Part of the API reference: index in [api.md](../api.md).

## Available endpoints

### `GET /api/health`

Status of the service itself.

```json
{ "ok": true, "db": "ok", "readonly": true, "sampled_at": "2026-12-01T23:17:02Z" }
```

### `GET /api/today`

Active projects, parking lot count and warnings.

- `active`: list of active projects (project format, below).
- `parking_lot_count`: how many projects are in the parking lot (not counting archived ones).
- `warnings`: warning texts. Currently: more than 3 active, and active ones without a next action.
- `secret_alerts`: critical secrets (required, or prod `secret`) absent from the vault or with overdue rotation: `[{project, env, key, reason, href}]` (zvault phase 3; see [cofre.md](../cofre.md)).
- `load`: cognitive load, `{value, total, parts, active, pending_approvals, open_incidents, active_without_next}`; `total` (= `value`) is the sum of the four portions and `parts` brings them as `{ativos, aprovacoes, incidentes, sem_proxima_acao}` (active, approvals, incidents, without next action). `aprovacoes` = `requested` jobs + tasks in `proposta`; `incidentes` = `events` with `kind=incident` and empty `resolved_at`. The old flat fields remain.

### `GET /api/projects?include_archived=false`

All projects. Archived ones are left out unless `include_archived=true`.

```json
{ "sampled_at": "…", "projects": [ { "slug": "z-cockpit", "...": "..." } ] }
```

**Project format:**

| Field | Type | Meaning |
| --- | --- | --- |
| `id` | integer | internal identifier |
| `slug` | text | folder name in `/data/git/z-one` (key of the routes) |
| `name` | text | displayed name |
| `category` | text | `saas`, `game`, `bot`, `infra`, `devocional` or `outro` |
| `stage` | text | `ideia`, `prototipo`, `mvp`, `beta`, `producao`, `manutencao` or `arquivado` |
| `is_active` | boolean | counts in the rule of 3 |
| `parking_lot` | boolean | outside the rule of 3, visible |
| `next_action` | text or null | next action |
| `next_action_at` | date or null | when the next action was defined |
| `review_at` | date or null | next review |
| `created_at`, `updated_at` | date | creation and change records |
| `rag` | text | `red`, `yellow` or `green`: the worst of Operação (Operation) and Momentum (see `rag_detail`) |
| `rag_detail` | object | `level`, `reason` (which axis drove it), `unknown` (signals without data), `operation` and `momentum`, each with `level` (`green`, `yellow`, `red` or `unknown`) and `signals` (`level`, `value`, `reason` per signal) |

### `GET /api/settings/today_layout`

Layout chosen for the **Hoje** (Today) screen.

```json
{ "layout": "cards", "default": true }
```

`layout` is `cards`, `list` or `stage`. `default: true` when Hil has not chosen yet.

## Change log

After a merge into `main`, a relevant push, staging or production, the agent records the change. The 30 most recent records are kept complete; beyond that, whoever completed the task writes a summary of the oldest ones.

### `GET /api/projects/{slug}/changes?limit=30`

Returns `full_count`, `full_limit` (30), `needs_summary`, `summaries` (newest first) and `changes` (complete records, newest first).

### `POST /api/projects/{slug}/changes` (write)

```json
{ "env": "prod", "kind": "deploy", "ref": "abc123", "what_changed": "…", "why": "…",
  "files": ["server/app.py"], "verification": "…", "pending": "…" }
```

- `env`: `repo`, `homol` or `prod`. `kind`: `merge`, `push`, `deploy` or `outro`.
- `occurred_at`: optional (default: now, UTC). `files`: list or comma-separated text.
- Response **201** with the record, `full_count` and `needs_summary`. With `needs_summary: true`, the agent must summarize.

### `POST /api/projects/{slug}/changes/summaries` (write)

Body: `{ "body": "resumo…" }` (resumo = summary). Summarizes all complete records outside the 30 most recent and stores the period and quantity covered. **409** if there is nothing to summarize.

## PRDs

A PRD is a doc of the project's `.docs/` with the `prd` tag in the header (single source of truth; see [fonte-unica.md](../fonte-unica.md)). The `prd` tag is reserved for PRDs: do not use it as the subject of another doc (it would then appear in the PRD list). The sections of a PRD are its children and do not count as separate PRDs (a doc whose parent also has the `prd` tag). The text and history are those of the doc and of git; read and edit on the **Conhecimento** (Knowledge) screen. The old `projects/{slug}/docs` routes and the `project_docs` table no longer exist.

### `GET /api/projects/{slug}/prds`

Lists the PRDs, without the body: `{ "sampled_at", "project", "prds": [{ "id", "title", "summary", "status", "updated", "tokens", "path", "sections" }] }`. `id` is the doc id (opens in `GET /api/knowledge/doc/{id}`); `status` is the header's (`draft`, `stable`…); `sections` is the number of direct children. It comes from the `zk` index, which the collector updates every hour and doc management updates on writing. In `GET /api/agent/context`, the `prds` field brings the same list.
