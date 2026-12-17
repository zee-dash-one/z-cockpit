---
id: cockpit.grok-quotas
title: "Grok Build: plan limit on the Quotas tab"
summary: "How the host snapshot records the Grok plan and the collector inserts grok:plan. Read when touching the measurement or the snapshot unit."
kind: reference
tags: [grok, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Grok Build: plan limit on the Quotas tab

## Context

The Grok Build plan percentage enters the Quotas tab through the `grok:plan` row. The calculation and the command live in the server repository (`scripts/grok-usage-report.py`); this node only says what the cockpit does with the output. Read [snapshot](#snapshot) and [rows](#rows).

## Snapshot

The `z-cockpit-host-snapshot` timer runs as root and calls the script as `melchior`:

```bash
runuser -u melchior -- /usr/bin/python3 -I <server-repo>/scripts/grok-usage-report.py --json
```

The output goes to `/opt/data/z-cockpit/host/grok-usage.json`. The script does not print the raw JSON of `grok usage`. If it exits with an error, the previous file remains and ages (5 min).

The cockpit request to Grok uses `--sandbox disabled`. With `--sandbox enabled` (`workspace` profile), a task command does not write `~/.grok/agent-host`, and `grok usage` cannot open the socket. The snapshot measures outside the job; disabling the sandbox in the request is so the task can also measure.

`grok usage` writes sqlite and a socket in `~/.grok` and a policy in `~/.cursor`. The unit keeps `ProtectHome=read-only` and allows writing only in those two folders (`ReadWritePaths`). Without this the command fails with a read-only file system and the row is not created.

## Rows

The collector (`server/collectors/quotas.py`, source `grok-usage`) requires the JSON `v: 1` with the script's keys. Anything else is `BadFormat`: nothing is written.

For `kind: plan`, each window becomes a row:

| Field | Example measured on 2026-12-17 |
| --- | --- |
| provider | `grok:plan` |
| window | `monthly` (also `weekly`, if the script sends it) |
| used | 5286 (52.863% in hundredths) |
| lim | 10000 |
| reset_at | `2026-12-26T22:27:54Z` (field `resets_at` of the window; empty in the other sources) |

The screen shows the percentage with one decimal place (`52,9%`) and the label "Plano" (Plan). It does not show the hundredths as if they were tokens. On the agent card, the plan's monthly window gets the sentence "Ciclo mensal reinicia em" (Monthly cycle restarts on) with that date; without `reset_at` the sentence says there is no date, and none is made up. `kind` `team` or `no_billing` writes zero rows: no cap is made up. With a fresh snapshot, a `grok:plan` row from another source is discarded.
