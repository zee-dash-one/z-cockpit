---
id: cockpit.modelo-dados.tabelas
title: "Data model: base tables"
summary: "Core, append-only observation, database, vault mirror, action and history tables, with columns and roles. Read when looking for what a table stores."
kind: reference
tags: [modelo-dados, tabelas, sqlite]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-28
---

# Data model: base tables

## Context

Base tables of the cockpit: core (projects, tasks), append-only observation, databases, mirror of vault metadata, actions and history. DDL in [`db/schema.sql`](../../db/schema.sql). Principle in [modelo-dados.md](../modelo-dados.md).

## Core

| Table | Role |
| --- | --- |
| `projects` | one row per project; includes `next_action`, `is_active`, `parking_lot` |
| `project_links` | repo, deploy, runbook, docs, preview |
| `milestones` | milestones with a deadline; single source of the "next milestone" |

Important fields of `projects`:

- `slug` — stable key, same as the folder name in `/data/git/z-one`
- `stage` — ideia, prototipo, mvp, beta, producao, manutencao, arquivado
- `is_active` — rule of 3 (warning, not a block)
- `parking_lot` — out of focus, monthly review
- `next_action` — the field that supports the cockpit
- `review_at` — next review

There is no `status` or `milestone`/`milestone_at` in `projects`: the project state is `stage` + `is_active`/`parking_lot`, and milestones live only in the `milestones` table.

### Tasks: type, subtasks and routine

`tasks.kind` (`tarefa` default, `complexa`, `recorrente`), `tasks.parent_id` (subtask: id of the complex one; a single level; `ON DELETE CASCADE`) and `tasks.routine_id` (recurring: the routine that fires it; `ON DELETE SET NULL`). Index `idx_tasks_parent`. `POST` with `parent` creates subtask `<mãe>.NN` (parent code). `PATCH` with `parent` sets `parent_id` on an already existing simple task and does not change `code`. The state of the complex one is derived from the subtasks (`jobs_core.sync_parent`). Design in [cerebro-tipos-de-tarefa.md](../cerebro-tipos-de-tarefa.md).

### Tasks: assignee

`tasks.assigned_to` (`TEXT`, null = no assignee) holds the slug of the agent the task was assigned to. It is only data: assigning executes nothing, and the agents read it in `GET /api/agent/context` (`assigned_to_me`). No foreign key: the API validates against the union of `jobs_core.AGENTS` and active `agents.slug` (`revoked_at IS NULL`). Index `idx_tasks_assigned (assigned_to, status)`. The column enters existing databases through `COLUMN_MIGRATIONS` (idempotent).

## Observation (append-only)

| Table | Contents |
| --- | --- |
| `checks` | HTTP status, latency per URL and instant |
| `certs` | host, validity, days remaining |
| `deploys` | ref, origin (`manual`/`ci`/`hook`/`job`), success, note, `env` (`homol`/`prod`), `commit_sha`, `job_id` (the runner writes one row per completed `deploy` job; partial unique index on `job_id`) |
| `backups` | service, path, size, success |
| `quotas` | provider, window, used, limit, reset |
| `agent_runs` | agent, model, task, status, tokens, quota before/after, artifact, error |

`agent_runs.quota_before`/`quota_after` measure **free tier consumption**, not money. Cost in R$ is out of scope.

## Databases

| Table | Role |
| --- | --- |
| `databases` | curated registry: project, engine, scope, path, criticality, budget |
| `db_stats` | append-only observation per collection |
| `net_targets` | network probe targets defined by the owner: `label`, `kind` (`tcp`\|`dns`), `host`, `port`, `enabled` (maximum 20) |
| `net_traffic` | `rx_bytes`/`tx_bytes` counters per interface (`iface`, `ts`), 1 row per minute, aggregated bytes only; key (`iface`,`ts`); the rate is computed on read |
| `net_samples` | measurement per target and collection (`ok`, `latency_ms`, `error` in a fixed category); `target_id` NULL = Tailscale, with `detail` JSON of safe fields only; CASCADE when the target is deleted |

`databases.engine` accepts `sqlite`, `d1`, `convex`, `supabase`, `postgres`, `outro`. Only `sqlite` has a file and, therefore, `db_stats`. `scope` separates `production` from `local`/`dev` — the local copy never represents production.

`db_stats` stores: size (db + wal + shm), pages, free pages, journal mode, schema hash, `user_version`, last write, result of `quick_check` and open time. Details in [bancos.md](../bancos.md).

## Vault (phase 2)

The cockpit **does not store secrets**. It stores the metadata mirror of the `zvault` component:

| Table | Role |
| --- | --- |
| `secrets` | project, environment, key, reference, sensitivity, required, deadline, last value change, last use, last read, presence (written only by the `vault` collector) |
| `secret_access` | audit of reveals by the cockpit (actor, action, result, time), without value; rotation does not go through the cockpit |

`secrets.ref` points to the vault (`z-vault://devotio/prod/STRIPE_SECRET_KEY`). The encrypted value lives only in the `vault.db` of `zvault`, with its own key. Details in [cofre.md](../cofre.md).

## Actions and history

| Table | Contents |
| --- | --- |
| `jobs` | execution request with `state`, fixed payload, approval and result; `template_id` when created by the UI from a fixed template; `kind` among `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (this one links to a row of `knowledge_changes`, see [conhecimento-derivacao.md](conhecimento-derivacao.md)) |
| `agent_run_grants` | execution permission per agent (task 40): `auto_run`, `tiers_json`, `repos_json`, `daily_limit`, `expires_at` (NULL = no limit), `allow_sensitive`, who granted and revoked; one active per agent (partial unique index `revoked_at IS NULL`), history preserved. A job pre-approved by it has `approved_by = 'permissão:<agente>'` |
| `collect_requests` | on-demand collection request (`/api/sync`, `/api/databases/{id}/check`, `/api/network/targets/{id}/check`); executed by the collector timer |
| `events` | incident, decision, note, alert; `resolved_at` to close |

`jobs` states: `requested` → `approved` or `rejected` → `running` → `done` or `failed`; `expired` after 24h without approval.

`collect_requests` states: `requested` → `running` → `done` or `failed`.
