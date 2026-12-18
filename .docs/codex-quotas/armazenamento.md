---
id: cockpit.codex-quotas.armazenamento
title: "Codex quotas: storage, refresh and states"
summary: "Where the Codex windows are stored, how partial failures and attempts are recorded, cadence, states per window, API fields and what the screen shows."
kind: reference
tags: [codex, quotas, armazenamento]
parent: cockpit.codex-quotas
status: stable
updated: 2026-12-29
---

# Codex quotas: storage, refresh and states

## Context

What happens to a Codex reading after the [official source](../codex-quotas.md#official-source): a failure never erases the last good measurement and an old reading always appears as old. `host-snapshot.sh` is installed separately, as root, because `deploy.sh` only copies the app.

## Rules

- **Where it lives:** table `quotas`, provider `codex:plan`, windows `5h` and `weekly`. `ts` is the real instant of the measurement, `used` is hundredths of a percent over `lim` 10000 and `reset_at` is the reset of the window itself.
- **Partial failure:** the window that did not come keeps its last row, with date and reset.
- **Attempts:** `host-snapshot.sh` writes `codex-quota-status.json` (`attempted_at`, `ok`, `interval_minutes`). A failing collection does not overwrite `codex-quota.json`.
- **Cadence:** `CODEX_QUOTA_INTERVAL_MINUTES`, default 1. The reading is valid for three cycles, at least 5 minutes. To change it, use a systemd drop-in on `z-cockpit-host-snapshot.service` with `Environment=CODEX_QUOTA_INTERVAL_MINUTES=5`.
- **States per window:** `ok`; `failed` (last attempt failed or the newest collection came without the window); `stale` (old measurement or reset already passed); `missing` (never measured). Only `missing`, or `failed` without an earlier measurement, comes without a percentage. A failure does not become zero.
- **API:** `GET /api/agents/overview` brings `codex_plan` (`interval_minutes`, `attempted_at`, `windows[]` with `window`, `state`, `used_pct`, `resets_at`, `sampled_at`). The `codex:plan` quota rows carry `state` and `available`. `codex_windows` and `codex_paid` remain.
- **Screen:** the Codex card and page read `codex_plan.windows[]`. They show used, available, renewal, countdown and last update. Outside `ok`, the last measurement stays with its date and the notice. Without `used_pct` the line says "sem medição" (not measured), never 0. The `codex:plan` bars leave the card's local meters, so as not to duplicate the official quota.
- **Signal and alerts:** an already renewed window leaves the general signal and the alerts; an old reading within the window keeps counting.
- **Limit:** an account without official windows (free plan) appears as `failed`, because the collector does not distinguish this case from a failure.
