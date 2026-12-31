---
id: cockpit.api.rotinas
title: "API: routines, rule gate and events"
summary: "Routines (CRUD, pause, resume), gate rules, routine settings and `pipeline_events` events. Read when creating or changing a routine through the API."
kind: reference
tags: [api, rotinas, agendamento, eventos, portao]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: routines, rule gate and events

> **TL;DR:** Routes: `/api/routines` (POST, PATCH, pause, resume, run-now, DELETE, settings), `PUT /api/gate-rules`, `DELETE /api/gate-rules/{id}`, events read-only.

## Context

Plan 09, phase 1: a routine never executes, it only creates jobs; `hil` with a local session and agents with the server `editar` action write. Design in [agendamento.md](../agendamento.md). Part of the API reference: index in [api.md](../api.md).

## Routines, execution rules and events (plan 09, phase 1)

Design in [agendamento.md](../agendamento.md). Routine = everything that runs without Hil clicking. It **never executes**: the
clock (`python -m server.routines --tick`, `z-cockpit-tick` timer, 1 min) evaluates the gate and creates jobs through the
usual path (agent permission, approval, runner). No route executes anything.

## Reading

Follows `COCKPIT_AUTH_READS`, like the other reads. Agents read the routines and the events.

| Route | Returns |
| --- | --- |
| `GET /api/routines?owner=` | `{"routines": [...]}`: `id`, `name`, `description`, `owner`, `trigger {kind, expr, timezone}`, `action {kind, params, implemented}`, `enabled`, `paused_at`, `paused_by`, `paused_reason`, `fail_streak`, `next_due_at`, `last_due_at`, `max_retries`, `retry_delays_min`, `heartbeat_timeout_min`, `rules` (own rules), `last_run_at` and `last_state` (last trigger), `used_today` (triggers that counted toward the day limit, in the routine's time zone) |
| `GET /api/routines/{id}` | one routine (deleted: 404). The list and the detail include the target's `scripts` (names, paths, gaps) and `script_gaps` |
| `GET /api/routines/{id}/runs?limit=50` · `GET /api/routines/runs?routine_id=&state=&limit=` | triggers: `scheduled_for`, `attempt`, `state` (`processando`, `pendente`, `aguardando`, `concluido`, `falhou`, `pulado`, `so_aviso`, `cancelado`), `decision` (`passou`, `fila`, `pulou`, `so_avisar`), `reason`, `failure_kind`, `job_id`, `not_before`, `result` |
| `GET /api/routines/catalog` | closed vocabulary: actions (with `implemented`, `idempotent` and the parameter schema), trigger types, rule types, event types |
| `GET /api/routines/settings` | global defaults: `max_agent_jobs` (5), `max_script_jobs` (2), `heartbeat_timeout_min` (30), `max_retries` (3), `retry_delays_min` ([1, 5, 30]), `max_fires_per_tick` (10) |
| `GET /api/gate-rules?routine_id=&scope=global` | rules: `id`, `routine_id` (null = global), `kind`, `params`, `enabled`, `description` |
| `GET /api/pipeline-events?routine_id=&kind=&agent=&job_id=&severity=&since_id=&before_id=&limit=100` (also `GET /api/routines/pipeline-events`) | events, newest first: `ts`, `kind`, `severity` (`info`, `aviso`, `critico`), `message` (Portuguese), `routine_id`, `run_id`, `job_id`, `agent`, `detail` (redacted). Pagination: `next_before_id` (id of the last one on the page, or `null` if the page came incomplete) goes in `before_id` |
| `GET /api/routines/status` | clock and concurrency: `last_tick_at` (last successful tick, `engine_state.tick_last_at`; `null` = never ran), `tick_age_s`, `stalled` (age above `stall_after_min`, default 5), `running_agent_jobs`, `running_script_jobs`, `limits {max_agent_jobs, max_script_jobs}` |

## Writing

The human `hil` with an own `local` session, or an agent token with the `editar` action on the server (Hil's decision,
2026-12-30). The author goes into the event. **401** without a session; **403** agent without that action, another user, `stub` mode, borrowed session or `Origin` of another host. Strict body (extra
field, wrong type or missing: **422** with `detail = [{"field", "message"}]` in Portuguese), up to 16 KB (**413**).

### `POST /api/routines` (201)

```json
{ "name": "despachar-tarefas", "description": "pega tarefas prontas", "owner": "servidor",
  "trigger": {"kind": "cron", "expr": "*/10 * * * *", "timezone": "America/Sao_Paulo"},
  "action": {"kind": "despachar_tarefas", "params": {"max_jobs": 5}},
  "enabled": true, "max_retries": null, "retry_delays_min": null, "heartbeat_timeout_min": null }
```

- `name`: `[a-z0-9][a-z0-9_-]{1,59}`, unique among non-deleted routines (**409** if repeated). `owner`: `servidor`
  or an agent from the execution list.
- `trigger.kind`: `cron` (5 fields, only digits and `* , - /`, up to 100 characters, without names or `@daily`; an expression
  that never fires is rejected) or `intervalo` (minutes, 1 to 10080, digits only). `evento` is modeled and still
  rejected. `timezone`: IANA name (default `America/Sao_Paulo`); the cron and the day limit use this time zone.
- `action.kind`: closed vocabulary. Implemented: `despachar_tarefas` (`params: {"max_jobs": 1..50}`,
  default 5) and `resumo_diario` (`params: {}`; fixed script, no agent: see Alerts). `rodar_agente`, `script_zcron` and `coletor` are modeled (parameters validated) and rejected with
  "ainda não implementada" (not implemented yet). There is never a free-text command.
- `max_retries` (0 to 3), `retry_delays_min` (1 to 3 waits of 1 to 1440 min), `heartbeat_timeout_min` (1 to 1440):
  `null` = global default.

### `PATCH /api/routines/{id}`

Accepted fields: `description`, `trigger`, `action_params` (of the same action), `enabled`, `max_retries`,
`retry_delays_min`, `heartbeat_timeout_min`. `name`, `owner`, the action type and the state fields (`paused_at`,
`fail_streak`, `next_due_at`) are not editable (**422**). Changing the trigger recalculates the next firing.

### `POST /api/routines/{id}/pause` · `POST /api/routines/{id}/resume` · `DELETE /api/routines/{id}`

Pausing does not cancel jobs already created. Resuming (including a routine paused by the gate for consecutive failures) zeroes
`fail_streak`, cancels pending attempts and recalculates the next firing; `hil` or an agent with the server `editar` action resumes. Deleting is a soft delete:
the name becomes free, the routine's rules go away, the triggers and events remain.

### `POST /api/routines/{id}/run-now`

Receives an empty body and returns **202** with the requested trigger. The clock picks up the trigger on the next pass with a free slot, applies the same gate and forwards any job through the approval and runner flow. The request preserves `next_due_at` and `last_due_at`. A request that is queued or processing is reused. A disabled or paused routine returns **409**. The `routine.manual_requested` event records the author.

Enabling and disabling use `PATCH` with `enabled`. An existing pause stays in force until resumed.

### `PUT /api/gate-rules` · `DELETE /api/gate-rules/{id}`

```json
{ "routine_id": 12, "kind": "limite_dia", "params": {"max": 3}, "enabled": true }
```

`routine_id` required and explicit (`null` = global rule). One rule per type and scope: the `PUT` creates or
replaces. The routine's rule wins over the global one of the same type; a disabled rule is ignored. Types and parameters:

| Type | Parameters (all required; `null` where indicated) | Effect |
| --- | --- | --- |
| `janela` | `inicio`, `fim` (`HH:MM`), `dias` (list of `dom seg ter qua qui sex sab` or `null` = all), `fuso` (IANA) | outside: `pulou`. `fim < inicio` crosses midnight (the early-hours part belongs to the start day) |
| `uma_por_vez` | none | `pulou` if the routine has an open trigger or a `requested/approved/running` job created by it |
| `limite_dia` | `max` (integer 1..10000 or `null` = no limit) | `pulou` on reaching it; counts triggers and attempts that passed on the day in the routine's time zone |
| `aprovacao` | `modo`: `automatica_por_permissao` (default) or `sempre_humana` | `sempre_humana`: decision `fila`, the job is born `requested` |
| `recursos` | `carga_max` (per CPU), `memoria_livre_min_mb`, `disco_livre_min_pct` (each one or `null`; at least one) | `pulou` with the value read; read failed = `pulou` |
| `pausa_por_falha` | `falhas` (1..100 or `null` = never) | N consecutive final failures pause the routine; without a rule = 3 |
| `sensivel` | `modo`: `bloquear` or `pedir_aprovacao` | applies to the routine (name/description) and, on dispatch, to each task |
| `so_avisar` | optional `severidade`: `info`, `aviso` (default) or `critico` (an old `{}` counts as `aviso`) | never creates a job: writes `gate.skipped` and `routine.notice` (with the severity) and opens the `rotina.aviso` alert |

### `PUT /api/routines/settings`

Body with the six keys of `GET /api/routines/settings`, all required. `max_agent_jobs` 1..8 (how many agents run together; only the same agent or the same project wait, see [execution](../seguranca/execucao.md)),
`max_script_jobs` 1..16, `heartbeat_timeout_min` 1..1440, `max_retries` 0..3, `retry_delays_min` with one wait
per retry, `max_fires_per_tick` 1..100.

### Events (`pipeline_events`)

Read-only through the API; there is no route to write, edit or remove. Types: `routine.created|updated|paused|resumed|
deleted|due|notice`, `rule.set|deleted`, `settings.updated`, `gate.passed|queued|skipped`, `job.created`,
`run.started|succeeded|failed|timeout|retry_scheduled|cancelled`, `dispatch.agent_paused`, `tick.slow` and, from phase 2,
`alert.raised|resolved|reminded|acknowledged|dismissed`, `channel.set|test`, `notify_rule.set|deleted`,
`alert_settings.updated`, `delivery.failed` (the alert engine writes these and never consumes them) and `seed.examples`
(operator command `python -m server.routines_cli`, see [agendamento.md](../agendamento.md)). `run.failed` brings
`detail.nova_tentativa` (true = it will still retry; the alert only opens on the final failure). Retention: 90 days.

## Routines in place of cron (2026-12-13)

- Actions: `script_zcron` creates a `script` job with a target from the `script` list of `/etc/z-cockpit/job-targets.json`; what runs it is `z-cockpit-script-runner` (`melchior` user). `rodar_agente` delivers a simple or recurring task to an agent, under its permissions; the recurring one goes back to `aberta`.
- `evento` trigger: `tarefa_aprovada`, `execucao_terminou` or `alerta_aberto`.
- `POST /api/routines/propose`: an agent proposes; the routine is born disabled until someone with write access enables it (up to 5 waiting per author).
- Quota resets: routines linked to tasks servidor#S-03, S-04 and S-05 (before, they were 3 crontab lines).
