---
id: cockpit.agy-quotas
title: "Antigravity (AGY): account usage in the Quotas tab"
summary: "How the host snapshot records AGY account usage, what the collector inserts and what is still to be deployed. Read when changing the measurement or the snapshot unit."
kind: reference
tags: [agy, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Antigravity (AGY): account usage in the Quotas tab

## Context

The real usage of the Google Antigravity account enters the Quotas tab through the `agy:gemini` and `agy:3p` rows. The account and the command live in the server repository (node `agy-quotas`, `scripts/agy-usage-report.py`); this node says what the cockpit does with the output. Read [snapshot](#snapshot), [rows](#rows) and [deployment](#deployment).

## Snapshot

The `z-cockpit-host-snapshot` timer runs as root and calls the script as `melchior`:

```bash
runuser -u melchior -- /usr/bin/python3 -I <server-repo>/scripts/agy-usage-report.py --json
```

The output goes to `/opt/data/z-cockpit/host/agy-usage.json`. If the script exits with an error, the previous file stays and ages. The unit keeps `ProtectHome=read-only` and allows writing in `~/.gemini/antigravity-cli`, where `agy` can renew cache and token.

`agy` also tries to write to `~/.npm` and `~/.local/bin`; the failure does not affect the measurement.

## Rows

The collector (`server/collectors/quotas.py`, source `agy-usage`) requires the `v: 1` JSON with the script's keys. Otherwise, `BadFormat`: nothing from this source is written.

| Field | Value |
| --- | --- |
| provider | `agy:gemini` (Gemini) or `agy:3p` (Claude/GPT) |
| window | `5h` or `weekly` (also `daily` and `monthly`, if the script sends them) |
| used | percentage used in hundredths |
| lim | 10000 |
| reset_at | ISO UTC date, or empty when the window has not started yet |

With the snapshot read, `agy:tokens` and `agy:requests` from `agent-control` are discarded; the `1m`/`30m` rate limits remain. The local quota rows already written to the database receive a "closed" row (without usage) and leave the screens. The screen shows only the percentage.

The `5h` window enters the Quotas tab and the quota signal of **Hoje** (Today) (`quota_overview`). It does not fire the `cota.agente` alert or appear in the run summary (`/overview`), which look only at `daily`, `weekly` and `monthly`.

## Deployment

After changing the snapshot script, the unit or the collector (it changes the host, so it requires Hil's "sim" (yes)):

1. Copy `deploy/bin/host-snapshot.sh` to `/opt/z-cockpit/bin/`.
2. Copy `deploy/systemd/z-cockpit-host-snapshot.service` to `/etc/systemd/system/` and run `systemctl daemon-reload`.
3. Update `/opt/z-cockpit/app` with the commit and restart `z-cockpit.service`.
4. Publish the front end with `deploy/publish-web.sh`.

Afterwards, check that `agy-usage.json` was created and that the Quotas tab shows the four rows.
