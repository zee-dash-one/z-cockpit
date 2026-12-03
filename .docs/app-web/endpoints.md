---
id: cockpit.web.endpoints
title: "Web app: screens and endpoints"
summary: "Screen-by-screen table of what each one reads and writes in the API, and the orbit map on Today. Read when touching a screen or checking which route it uses and whether writing needs a session."
kind: reference
tags: [web, app, api, endpoints]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: screens and endpoints

## Context

Single table: for each screen, the reads (`GET`) and the writes (which require a session), plus the z-orbit map on Today. Read when changing a screen, adding a route or checking write permissions. Route contract in [../api.md](../api.md); screen details in the children of the [index](../app-web.md).

## Screens and endpoints

| Screen | Read | Write (requires session) |
| --- | --- | --- |
| **Hoje** (Today) | `today`, `projects`, `infra`, `infra/summary` (**Infraestrutura** (Infrastructure) card), `jobs?state=requested`, `tasks?status=proposta`, `events?open=1` | none |
| **Portfólio** (Portfolio) | list: `projects`; project tabs (each fetches only its own): `tarefas` -> `tasks?project=`; `bancos` -> `databases`; `memoria` -> `projects/{slug}/changes?limit=30`; `prds` -> `projects/{slug}/docs?status=vigente`; `saude` (detail default) -> `databases` and `tasks?project=` | `PATCH projects/{slug}` (`next_action` on leaving the field; `is_active`); `PATCH tasks/{id}` / `POST tasks` only with `assigned_to` (assign task, also reads `agents`) |
| **Agentes** (Agents) | dashboard: `agents/overview`, `agents/runs?limit=50`, `settings/thresholds`, `jobs?state=requested`; `fila`: `jobs?limit=100`, `job-templates`; `execucoes`: `agents/runs?limit=50`; `propostas`: `tasks?status=proposta`; `acessos`: `agents`, `grants`; agent detail: `agents/runs?agent=`, `jobs?limit=100`; report/card: `jobs/{id}`, `tasks/{id}/reports` (with `report.actions` and the state of the action's job) | `POST jobs/{id}/approve` (428 with `confirm_token` -> double confirmation dialog -> resend) and `reject`; `POST jobs/{id}/actions/{action_id}` (fixed action from the report: creates the job `requested`; the button also approves and answers the double confirmation); `POST jobs/from-template` (only `template_id`); `POST tasks/{id}/approve`; `PATCH tasks/{id}` with `descartada` (reject); `PATCH tasks/{id}` with `assigned_to` (assign; agent detail reads `tasks?assigned_to=`) |
| Infra & Quotas (`#/infra[/<aba>]`, alias `#/infra-quotas`) | dashboard: `infra/summary`, `infra`, `network`, `settings/thresholds`; network: `network`; quotas: `infra`, `collect/status`, `settings/thresholds`; backup and databases: `infra`, `infra/summary`; certificates and host: `infra`; collectors: `infra`, `collect/status` | probe targets: `POST network/targets`, `PATCH`/`DELETE network/targets/{id}`, `POST network/targets/{id}/check` (owner only) |
| **Conhecimento** (Knowledge) | documents: `knowledge/tree` (`depth=0` and the project's), `knowledge/search`, `knowledge/doc/{id}` (`toc=1`, `section=`) or `doc?path=`; tabs `incidentes` and `eventos`: `projects`, `events?limit=60` | `POST events/{id}/resolve` |
| **Configuração** (Settings) | `settings/thresholds` | none (editing in `/cockpit/config/`) |
| **Tarefas** (Tasks) (`#/tarefas`, tabs `#/tarefas/complexas` and `#/tarefas/recorrentes`). Lists hide `feita` by default; the **Mostrar feitas** (Show done) switch (off) and the **Estado** (State) `feita` filter show them. A link with the task code opens it even if it is done. | `tasks` (brings `kind`, `progress`, `subtasks`, `routine`), `projects`, `routines` (only in the form) | `POST tasks` (create/propose), `PATCH tasks/{id}` (title, text, state, priority, dependencies; only what changed), `POST tasks/{id}/approve`; `PATCH tasks/{id}` with `assigned_to` (**Mais** (More) menu > **Atribuir** (Assign); also reads `agents`). "Apagar" (delete) is state `descartada` |
| **Mudanças** (Changes) (`#/memoria/<slug>`) | `projects`, `projects/{slug}/changes` | `POST projects/{slug}/changes`, `POST projects/{slug}/changes/summaries` |
| PRDs (`#/prds/<slug>`) | `projects`, `projects/{slug}/docs`, `.../docs/{id}` (read as text) | `POST projects/{slug}/docs`, `PATCH .../docs/{id}` (current, superseded; the latter with confirmation) |
| **Bancos** (Databases) (`#/bancos`) | `databases`, `projects` | `POST databases` (with `monitor` full/metadata), `POST databases/{id}/check`, `DELETE databases/{id}` (type the name; does not touch the file) |
| **Acessos** (Access) (`#/acessos`) | `agents`, `grants`, `projects` | `POST agents`, `PATCH agents/{slug}`, `DELETE agents/{slug}` (type the slug), `POST agents/{slug}/token`, `POST/PATCH/DELETE grants` |
| **Rotinas** (Routines) (`#/rotinas`) | list: `routines`, `routines/runs?limit=500`, `gate-rules?scope=global`, `routines/catalog`, `routines/settings`, `auth/me`; pipeline: `pipeline-events?limit=500`, `routines`, `routines/catalog`; routine: `routines/{id}`, `routines/{id}/runs`, `pipeline-events?routine_id=`, `routines/runs?limit=200`, plus catalog, defaults, global rules and `auth/me` | `POST routines`, `PATCH routines/{id}`, `POST routines/{id}/pause` and `resume`, `DELETE routines/{id}`, `PUT gate-rules`, `DELETE gate-rules/{id}` (only hil with a local session) |
| **Notificações** (Notifications) (`#/notificacoes`) | alerts: `alerts?include_dismissed=true&limit=500`, `alert-deliveries?limit=500`, `alert-channels`, `routines`, `auth/me`; channels: `alert-channels`, `alert-deliveries?limit=200`, `auth/me`; rules: `alerts/settings`, `notify-rules`, `alert-channels`, `alerts/catalog`, `routines`, `auth/me`; catalog: `alerts/catalog` | `POST alerts/{id}/ack`, `dismiss` and `task`, `POST/PATCH alert-channels`, `POST alert-channels/{id}/test`, `POST/PATCH/DELETE notify-rules`, `PUT alerts/settings` (only hil with a local session) |
| **Eventos** (Events) (under Knowledge) | `events` | `POST events`, `POST events/{id}/resolve` |
| Portfolio (detail) | (already listed) | `PATCH projects/{slug}`: `next_action` (on leaving the field), `is_active`, `stage` |

Orbit map: active projects (`today.active`) in the list and in the circle, with the groups "Operação" (Operation) and "Momentum" as `x/y` of known signals that are green; **no `progress`** (the API has no source). Inactive ones use the last commit (or `updated_at`). Infra rings: CPU, memory and each host disk; a ring disappears if the sample is `stale` or offline. Network and internet have no collector and are left out.
