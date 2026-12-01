---
id: cockpit.modelo-dados.retencao
title: "Data model: retention, collectors and backup"
summary: "Retention by data type, collector tables (task 02) and how to back up the database. Read when touching cleanup, collectors or backup."
kind: reference
tags: [modelo-dados, retencao, backup, coletores]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-28
---

# Data model: retention, collectors and backup

## Context

How long each piece of data lives, the collector tables and the consistent backup of `cockpit.db`. Collectors in [arquitetura.md](../arquitetura.md#collectors).

## Retention

| Data | Retention |
| --- | --- |
| `checks` | 30 days (daily aggregation afterwards) |
| `db_stats` | 30 days detailed; 1 year with one sample per day |
| `net_traffic` | 30 days (1 row per minute per interface, ~43 thousand rows per interface); then deleted |
| `net_samples` | 30 days detailed; 1 year with one sample per day per target (and per Tailscale) |
| `agent_runs` | 90 days |
| `events` | permanent |
| `deploys`, `backups`, `quotas` | 1 year |
| `secret_access` | 1 year (prod); 180 days (homol); 90 days (dev) |
| `jobs` | 90 days |
| `pipeline_events` | 90 days (the database refuses to delete earlier; daily cleanup of `server.collect`) |
| `alerts` | until Hil dismisses; dismissed ones deleted 90 days later (deliveries cascade), by the daily cleanup |
| `routine_runs` | follows the routine (no cleanup in this phase) |
| `collect_requests` (`done`/`failed`), `git_state`, `collector_runs` | 30 days |

Cleanup by `server.collect`, once a day, only with `DELETE ... WHERE ts < corte` (cutoff; never broad). Currently applied to `checks`, `git_state`, `collector_runs`, `collect_requests`, `pipeline_events` and dismissed alerts (90 days); `deploys`, `backups` and `quotas` (1 year) are left for later.

### Collector tables (task 02)

| Table | Contents |
| --- | --- |
| `git_state` | one row per project and collection: `last_commit_at`, `dirty`, `ok`, `error` |
| `todo_state` | current state per project: open and done checkboxes, files read and ignored |
| `collector_runs` | each collector run: `ok`, `items`, `error` (or warnings), short JSON `detail`; underpins `stale`/`unknown` |
| `project_links.internal` | 1 = internal network link, the http collector accepts loopback/link-local |

`quotas.provider` is `<agente>:<unidade>` (`codex:tokens`); `window` is `daily`, `weekly`, `monthly` or, from the rate limiter, `1m` and `30m`.
Accounts per provider (`ninerouter` collector, 2026-12-06): `<provedor>-<conta>:requests` (`openrouter-openrouter_main:requests`),
`window` `daily`, `used` = requests of the UTC day, `lim` = limit from `quota_contas` (default 1000). A row with null `used` and
`lim` = account that left (inactive): it ends the series and is ignored by detectors and screens. The input snapshot
(`ninerouter-openrouter.json`, in `COCKPIT_HOST_SNAPSHOT_DIR`) is not stored in the database; only the result becomes a row of
`quotas` and `collector_runs` (`detail`: `ativas`, `inativas`; never names).

## Backup

1. Consistent copy: `sqlite3 cockpit.db ".backup '${COCKPIT_BACKUP_DIR}/z-cockpit-YYYYMMDD.db'"`
2. Daily, keeping 7 days.
3. The cockpit itself shows the age of the backup in the Infra view — including its own.
