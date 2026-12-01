---
id: cockpit.api.erros
title: "API: error codes and planned routes"
summary: "Table of error codes (400, 403, 404, 409, 422, 428, 503, 202), planned routes and the routines clock. Read when interpreting an error."
kind: reference
tags: [api, erros, planejado]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: error codes and planned routes

> **TL;DR:** No active routes besides what the table cites; also check the errors in each child.

## Context

Error codes common to the routes, what does not exist yet and the routines clock command (no HTTP route). Part of the API reference: index in [api.md](../api.md).

## Errors

| Code | When |
| --- | --- |
| 400 | PATCH without any field; `from-template` with a field besides `template_id` |
| 409 | job is not `requested` (approve/reject again, expired or rejected) |
| 428 | `deploy`/`restart_service`: the `confirm_token` is missing (the response brings the token) |
| 403 | write with the service in read-only mode (`COCKPIT_READONLY=1`) |
| 404 | project not found |
| 503 | database busy (locked by another write) when registering, changing or removing a network target |
| 422 | unknown field or value outside the list (includes invalid `collector` in `/api/sync`) |
| 202 | `POST /api/sync`: request recorded, not yet executed |

## Planned (does not exist yet)

These routes are decisions already made, but they are not implemented. They do not depend on anything besides authentication and what is in the corresponding task.

| Route | What for | Task |
| --- | --- | --- |
| `GET /api/projects/{slug}/decisions` | project decisions (ADR) | 08 |
| `GET /api/alerts`, `PATCH /api/alerts/{id}` | bell alerts (phase 2 of plan 09: acknowledge, dismiss) | 09 |

See [arquitetura.md](../arquitetura.md) for the components and [modelo-dados.md](../modelo-dados.md) for the tables.

### Routines clock (command line, no HTTP route)

`python -m server.routines --tick` (replaces `python -m server.task_cron`). One pass; prints JSON
`{"fired": [ids de disparo], "skipped": n, "failed": n, "reconciled": n, "busy": bool, "elapsed_ms": n}` (ids de disparo = trigger ids).
The `despachar_tarefas` action keeps the rules of the old task cron (selection, permission, tier, 24 h, 3 failures of the
agent), now with `requested_by = "rotina:<nome da rotina>"`, the same `task_events.actor` and `source = "rotina"`;
the compact result (`created`, `skipped_by_reason`, `paused_agents`, `stopped`) is stored in `routine_runs.result_json`. Rules and
audit in `.docs/seguranca.md` (Routines and gate).
