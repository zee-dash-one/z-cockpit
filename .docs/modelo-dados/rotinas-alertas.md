---
id: cockpit.modelo-dados.rotinas-alertas
title: "Data model: routines, alerts, channels and deliveries"
summary: "Scheduling v2 tables: routines, gate, events (phase 1), alerts, channels and deliveries (phase 2). Read when touching routines or notifications."
kind: reference
tags: [modelo-dados, rotinas, alertas, canais]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-28
---

# Data model: routines, alerts, channels and deliveries

## Context

Tables of plan 09 (scheduling v2): phase 1 (routines, gate, events) and phase 2 (alerts, channels, deliveries). Design in [agendamento.md](../agendamento.md); rules in `server/routines.py` and `server/gate.py`.

## Routines, gate and events (plan 09, phase 1)

Design in [agendamento.md](../agendamento.md); rules in `server/routines.py` and `server/gate.py`.

| Table | Contents |
| --- | --- |
| `routines` | the routine: `name` (unique among the non-deleted ones), `owner` (`servidor` or agent), trigger (`trigger_kind` `cron`/`intervalo`/`evento`, `trigger_expr`, `timezone`), action (`action_kind` from the closed list, validated `action_params_json`), `enabled`, pause (`paused_at`, `paused_by` = hil or `portão`, `paused_reason`), `fail_streak`, `next_due_at` (UTC), `last_due_at`, `max_retries`, `retry_delays_json`, `heartbeat_timeout_min` (NULL = global default), `deleted_at` (soft delete) |
| `routine_runs` | each firing or retry: `scheduled_for`, `attempt` (1 = firing, 2–4 = retries), `state`, gate `decision` + `reason`, `failure_kind`, `job_id` (single job action), `not_before` (scheduled retry), `local_day` and `counted` (daily limit), `result_json`. `UNIQUE(routine_id, scheduled_for, attempt)` |
| `gate_rules` | execution rules: `routine_id` (NULL = global), `kind`, `params_json`, `enabled`; one per type and scope (`UNIQUE(COALESCE(routine_id, 0), kind)`) |
| `routine_settings` | global defaults (JSON key/value, closed keys): concurrency, timeout without heartbeat, retries and waits, firings per pass |
| `pipeline_events` | backbone of the automation: `ts`, `kind` (closed list; doc management writes `knowledge.change.proposed|approved|rejected|expired|applied|failed`, without content), `severity` (`info`/`aviso`/`critico`), `message`, `routine_id`, `run_id`, `job_id`, `agent`, `detail_json` (redacted). No FK; triggers refuse `UPDATE` and `DELETE` of an event less than 90 days old |
| `jobs.routine_run_id` | firing that created the job (NULL = manual) |
| `jobs.heartbeat_at` | last runner heartbeat while the job runs |

Firing states: `processando` → `pulado` | `so_aviso` | `concluido` | `falhou` | `aguardando` (single job) →
`concluido` | `falhou` | `cancelado`; a retry is born `pendente` and becomes `processando` when it comes due.

The old tables `schedules` and `alerts` (design of 2026-12-01, empty and unused) are deleted by `migrate()`
**only if empty**; an old `alerts` with data becomes `alerts_legacy_v1` (and `schedules` stays). `alerts` returns in phase 2
with another format. Phase 2 also recreates `routines` (same ids and columns) so that the CHECK accepts `resumo_diario`.

## Alerts, channels and deliveries (plan 09, phase 2)

| Table | Contents |
| --- | --- |
| `alerts` | one alert per transition: `fingerprint` (`<detector>:<chave>`), `source` (detector), `kind` (catalog), `severity`, `state` (`aberto`/`reconhecido`/`resolvido`), `summary` (short, redacted, no secret), `detail_json`, `count`, `oneshot` (single event: born resolved), `resolve_on_ack`, `first_at`, `last_at`, `resolved_at` + reason, `acked_*`, `dismissed_*`, `last_notified_at` and `reminders` (re-notice), `routine_id`, `job_id`, `project` (slug), `agent`, `task_id` (task opened by "Chamar agente" (Call an agent)). No FK. Partial unique index: one live per fingerprint |
| `channels` | `sininho` (id 1, seeded, cannot be deleted or turned off, unique), `telegram`, `email`: `name`, `enabled` (external ones are born 0), `config_json` (not secret), `secret_ref` (vault). Never the secret |
| `deliveries` | one send per alert and channel (`UNIQUE(alert_id, channel_id)`): `state` (`pendente`/`enviada`/`falhou`/`pulada`), `round` (re-notice rearms the same row), `attempts`, `next_attempt_at`, `claimed_at`/`claim_id` (sender's reservation), `sent_at`, `error` (fixed category), `reason`. Cascades when the alert is deleted |
| `notify_rules` | when an alert goes to which channels: `severity`, `kind` (exact or `x.*`), `routine_id`, `agent`, `project` (NULL = any), `channels_json`, `enabled`; the most specific wins |
| `alert_settings` | alert settings (JSON key/value, closed keys, invalid = default): re-notice, silences, quota windows and accounts, deadlines, delivery. The quota and disk threshold bands are the user's ruler (`ui_settings.signal_thresholds`); the old key `quota_faixa`, if it exists in the database, is ignored |
| `engine_state` | engine state: `tick_last_at` (last successful tick) and cursors `cursor:pipeline_events`, `cursor:deploys`, `cursor:deploys_backup` (deploy without recent backup), `cursor:project_changes` (born at the end of what already exists, in the migration: the bell starts empty) |
| `deploys.env` | `homol`/`prod` (NULL = not reported: generates no publication alert) |
| `deploys.commit_sha`, `deploys.job_id` | published commit (`[0-9a-f]{7,40}`, from the script's `z-cockpit-deploy-commit:` line; NULL = not reported) and the job that wrote it (2026-12-06) |
| `git_state.main_commit` | commit of `refs/heads/main` read locally by the git collector (without fetch); NULL = no main or unreadable (2026-12-06) |
