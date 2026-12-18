---
id: cockpit.codex-quotas
title: "Codex CLI: official source of the account quotas"
summary: "How the cockpit reads the Codex account windows: path from the host snapshot to the screen, official call, local monthly caps, cadence, access the unit needs and what the collector must never call."
kind: reference
tags: [codex, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Codex CLI: official source of the account quotas

## Context

The 5-hour and weekly windows of the Codex account come from the official client, inside the host snapshot, without inference. The local counters of `agent-control.sh` only apply to an account without those windows. See the [path](#path), the [official source](#official-source), the [caps and cadence](#local-caps-and-cadence) and the [access](#access-the-unit-needs). Storage and reading states are in [storage and refresh](codex-quotas/armazenamento.md).

## Path

1. `z-cockpit-host-snapshot.timer` runs `host-snapshot.sh` as root; it calls `codex-quota.py` as `melchior`.
2. `codex-quota.py` queries `account/rateLimits/read` on the `codex app-server`. If it fails, it uses the `token_count` events of a CLI session from the last 5 minutes. With neither, it exits with an error and the previous file stays.
3. The result goes to `/opt/data/z-cockpit/host/codex-quota.json` and each attempt to `codex-quota-status.json`.
4. `server/codex_quota.py` normalizes on read: `account_windows` (bars) and `account_is_paid` (hides the local cap).
5. The API exposes `codex_plan`, `codex_windows` and `codex_paid` in `GET /api/agents/overview`. `web/app/views/agentes.js` draws the official windows from `codex_plan`.

## Official source

Read from codex-cli 0.173.0 on 2026-12-22; recheck the schema when updating the CLI.

- **Call:** `codex app-server` over stdio, `initialize` and `account/rateLimits/read`. The schema comes from `codex app-server generate-json-schema --out <pasta>` (pasta = folder).
- **Authentication:** the ChatGPT login of the user that runs the CLI. Without it, error `-32600`, `codex account authentication required to read rate limits`. An API key was not tested.
- **Percentage:** `usedPercent` is the **used** amount, integer; the CLI's `/status` shows what is *left*. The collection preserves the value and the screen derives the available one.
- **Resets:** `resetsAt` in Unix seconds, one per window.
- **Optional fields:** `primary`, `secondary`, `resetsAt`, `windowDurationMins` and `rateLimitsByLimitId` may be null. The window is identified by duration (300 or 10080 min), not by position.
- **Outside the windows:** `individualLimit.remainingPercent` is **remaining** and concerns a spend limit. `account/usage/read` and the `account/rateLimits/updated` notification were not tested.
- **Never call** `account/rateLimitResetCredit/consume`: it changes the account.

## Local caps and cadence

The monthly caps come from `/opt/data/MALICE/scripts/agent-control.sh` ("Free tier" defaults: 1,000,000 tokens and 1,000 requests per month), which `/opt/data/MALICE/agent-control/limits.conf` may override. They count only what goes through that script, not the account.

| Stage | Cadence |
| --- | --- |
| host snapshot (`codex-quota.json`) | 60 s, or `CODEX_QUOTA_INTERVAL_MINUTES` |
| `quotas` collector | 180 s |
| API | reads the snapshot on each request |
| Agentes (Agents), Hoje (Today) and Infra screens | 5 s (`REFRESH.fastMs`) |

## Access the unit needs

The `app-server` writes state in `~/.codex` and does not start without it, so `z-cockpit-host-snapshot.service` keeps `ProtectHome=read-only` and adds `~/.codex` to `ReadWritePaths` (authorized by Hil). The cost: every command of that unit, including the root ones, can write in `~/.codex` (credential, configuration, sessions and databases). Without that line the query fails and the reading ages. The test `test_host_snapshot_keeps_home_read_only_and_allows_codex_state` covers it.

`host-snapshot.sh` limits each query to 20 s; `codex-quota.py` gives up after 12 s.
