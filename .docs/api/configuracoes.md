---
id: cockpit.api.configuracoes
title: "API: project writes and warning threshold bands"
summary: "Changing a project, the Today layout and the warning/danger bands of signals (`/api/settings/thresholds`). Read when changing thresholds or project fields."
kind: reference
tags: [api, configuracoes, limiares, projetos]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: project writes and warning threshold bands

> **TL;DR:** Routes: `PATCH /api/projects/{slug}`, `PUT /api/settings/today_layout`, `GET|PUT|DELETE /api/settings/thresholds`.

## Context

General writes with read-only mode (`COCKPIT_READONLY`) and the warning and danger bands configurable by the user. Part of the API reference: index in [api.md](../api.md).

## Writes (general)


Return **403** when `COCKPIT_READONLY=1` (code default). In production today they are allowed.

### `PATCH /api/projects/{slug}`

Changes fields of a project. Accepted fields: `next_action`, `next_action_at`, `stage`, `is_active`. Any other field produces **422**. No fields produces **400**.

- `is_active: true` takes the project out of the parking lot.
- Response: `{ "project": {…}, "warnings": [] }`. Exceeding 3 active produces a warning, but does not block.

### `PUT /api/settings/today_layout`

Body: `{ "layout": "cards" | "list" | "stage" }`. Any other value produces **422**.

### `GET|PUT|DELETE /api/settings/thresholds`

Warning and danger bands of the signals (single scale for the RAG and the Infra screen). Signals: `quota` (`warn_pct` 70, `danger_pct` 90), `commit` (`warn_days` 7, `danger_days` 14), `backup` (3 and 7 days), `cert` (`warn_days_left` 14, `danger_days_left` 7; inverted), `uptime` (`warn_failures` 1, `danger_failures` 3), `deploy` (`warn_days_without` 7), `network` (`latency_warn_ms` 300, `latency_danger_ms` 2500, `warn_failures` 1, `danger_failures` 3, `stale_after_s` 300; see [infra-rede.md](../infra-rede.md)), `traffic` (`out_warn_mbps`, `out_danger_mbps`: optional, absent by default = no band; Mbps), `database` (`warn_budget_pct` 80, `danger_budget_pct` 100, `wal_warn_mb` 64, `freelist_warn_pct` 25, `quick_check_small_days` 7, `quick_check_large_days` 30, `quick_check_large_mb` 200, `skip_check_above_mb` 2048; the large one must be smaller than the skip limit) `secrets_rotation` (80 and 100) and `disk` (`warn_pct` 80, `danger_pct` 90; disk usage in %, 0 to 100, ascending). Every signal has `enabled` (default `true`). The same scale applies to alerts: `quota` (`cota.agente` alert), `disk` (`disco.enchendo`) and `backup` (`backup.atrasado` and `deploy.sem_backup`).

- `GET` (open like the reads): `{effective, defaults, overrides, units}`. Only what differs from the default is stored.
- `PUT` (only the human owner; agent and another human receive 403, without a session 401): partial body merged over the current overrides, all or nothing. A body above 16 KB produces 413. A validation error produces **422** with `detail: [{field, message}]` in Portuguese: non-finite number, outside the plausible range (pct 0 to 1000, days 0 to 3650, integer failures from 1 to 100), wrong type, unknown field or signal, swapped unit (`unit` accepted only if equal to the fixed unit), warning not before danger (in cert, warning not greater than danger; in network, `latency_danger_ms` above 3000 and `stale_after_s` below 120).
- `DELETE` (only the human owner): returns to the factory default; without an override it is a no-op without an event.
- Every change writes a `note` event with who changed it, the field, the before and the after. A corrupted saved value produces a warning in the log and falls back to the factory default.
