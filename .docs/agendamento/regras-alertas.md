---
id: cockpit.agendamento.regras-alertas
title: Execution rules and alerts
summary: "Closed vocabulary of gate rules, alert and delivery states, severity and channels, approved catalog and approved routines. Read when creating a rule, alert or channel."
kind: reference
tags: [agendamento, portao, alertas, canais]
parent: cockpit.agendamento
status: stable
updated: 2026-12-28
---

# Execution rules and alerts

## Context

What the gate checks before creating a job (closed rule types, with parameters) and how a problem becomes an alert (by transition, one state per alert and one per delivery). Values marked as proposal belong to Hil and are editable on screen. Behavior in force in [nucleo.md](nucleo.md) and [motor-alertas.md](motor-alertas.md).

## Execution rules (closed vocabulary, chosen by Hil)

Each rule has a type and validated parameters; Hil turns them on, off and adjusts them on screen. First list:

| Type | Parameters | Effect when it blocks |
|------|------------|---------------------|
| `janela` | start and end time, days of the week, time zone | `pular` |
| `uma_por_vez` | (none) | `pular` if the routine still has an open job |
| `limite_dia` | integer or no limit | `pular` |
| `pausa_por_falha` | N consecutive failures | `pular` until Hil or an agent resumes (generates an alert) |
| `aprovacao` | `automatica_por_permissao`, `sempre_humana` | `pedir aprovação` |
| `so_avisar` | `severidade` (`info`, `aviso` default, `critico`) | creates only the event and the `rotina.aviso` alert, no job |
| `sensivel` | `bloquear`, `pedir_aprovacao` | handles security, deploy and vault (same word list as the permission) |
| `recursos` | limits of load, free memory and disk | `pular` (with the reason) |
| `dependencia` | another routine that must have succeeded | `pular` |

A new rule goes into the code **once** and becomes available to all routines. A gate decision always records the reason in Portuguese.

## Alerts (part of the pipe)

**Closed:**

- **By transition, not by log line:** "started failing" opens an alert; "went back to normal" resolves it (`alert.raised`, `alert.resolved`).
- **Alert state** (a single one, for all channels): `aberto → reconhecido → resolvido`, and `dispensado` separately. Hil acknowledges with "Ciente" (Acknowledge) in the bell or through the link sent in external messages.
- **Delivery state** (one per channel): `pendente → enviada | falhou | pulada`, with attempts and error. Telegram and e-mail confirm only **delivery**, never reading. "Read" applies only to the bell and to "Ciente".
- **No repeated notice:** the delivery is unique per alert and channel. An acknowledged alert does not fire other channels.
- **Channels are not per task:** the choice of channel belongs to the notice rule (and there is a global default). A task inherits what its routine defines.
- **Channels:** bell, Telegram and e-mail. A channel secret stays in the vault; the cockpit stores only the reference.
- **No migrated history:** the bell starts empty.

**Refinement (Hil, 2026-12-05: "quero refinar sim" (yes, I want to refine)):** catalog approved; values below are an **initial proposal**, all editable by Hil (thresholds belong to the user, never fixed in code).

### Severity and channels

| Severity | Channels | Re-notify while open |
|------------|--------|-------------------------|
| `info` | history and daily summary only | never |
| `aviso` | bell | every 24 h |
| `critico` | bell + Telegram | every 4 h, until Hil acknowledges |

**Configurable re-notification (Hil, 2026-12-05):** the intervals above are the initial default; each one is editable by Hil on the **Notificações** (Notifications) screen, per severity and per alert type. **Which quota windows alert** is also configuration per provider (`quota_alert_windows`); default: weekly and monthly; OpenRouter exception: daily.

General rules (proposal): an **acknowledged** alert stops re-notifying and using other channels; **no escalation** (Hil, 2026-12-05): there is no automatic channel switching; `critico` uses its rule's channels and the configurable re-notification; Telegram between 22:00 and 06:00 only for `critico` (Hil's schedule, configurable); silence per routine or type, at most 24 h for security; the **daily summary** (07:00, by e-mail and bell, configurable time) gathers open `info` and `aviso` and those resolved during the day.

### Alert catalog (approved) with proposed values

| Alert | Severity | Resolves when |
|--------|-----------|----------------|
| Publication to **prod** completed | aviso (+ Telegram) | immediate (one-off event) |
| Publication to **prod** failed | critico | next publication ok |
| Publication to **homol** (staging) completed / failed | aviso / aviso (+ Telegram) | same |
| Task in **danger** (high priority without an owner for N days; in progress stalled for N days; blocked by a stalled dependency) | aviso | task changes state |
| Vault: broker down | critico | broker responds |
| Vault: locked while a routine needs it (locking after 15 min is normal and does **not** alert) | aviso | unlocked |
| Overdue backup (warning / danger band) | aviso / critico | backup ok |
| Certificate about to expire (warning / danger band) | aviso / critico | renewed |
| Agent quota in the **long** windows (weekly and monthly; band of the user's yardstick, `thresholds.quota`). Daily window and rate limit (1 min, 30 min) do **not** alert, except per provider (below) | aviso / critico | below the band or reset |
| **OpenRouter** quota (exception): limit of 2000 requests per day, 1000 per account; only a daily window exists, so it alerts (band of the user's yardstick) **per account**, not by the total; the number of accounts and the limit of each are Hil's registration (today 2 accounts of 1000; a third may come in this month) | aviso / critico | below the band or daily reset |
| Job awaiting approval for more than 4 h | aviso | approved or rejected |
| Routine paused due to failures | aviso | Hil or an agent resumes |
| Clock (`tick`) stopped for more than 5 min | critico | `tick` returns |
| Service or container down | critico | back to normal |
| Disk filling up (`thresholds.disk` band, default 80 / 90) | aviso / critico | below the warning |
| Routine with the `so_avisar` rule fired | that of the rule (info / aviso / critico) | routine stops only notifying, is paused, disabled or deleted |
| Security: serial failing login; unusual vault access | critico | Hil acknowledges |
| Main ahead of prod | info (daily summary only) | published |
| Deploy without recent backup | aviso | backup ok |

### Approved routines

- **Daily summary** (07:00): jobs that ran, open tasks, quota, open alerts, what changed. The first to enable.
- **Backup restore test** (monthly), **weekly review** of stalled projects or ones without a next action, **secret rotation reminder**, **cleanup** of events older than 90 days.
- **Daily update of repos with a commit on main:** **open** (Hil has not yet decided what "update" means; if it means bringing changes into the local copies, only safe updates: never a repo with uncommitted changes, never merge or push).
