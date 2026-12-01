---
id: cockpit.agendamento.desenho
title: "Routines: principles, flow and data model"
summary: "The seven principles, the official names (routine, firing, gate, event, alert), the pipe and the new tables. Read before touching any part of routines."
kind: reference
tags: [agendamento, rotinas, eventos, modelo-dados]
parent: cockpit.agendamento
status: stable
updated: 2026-12-28
---

# Routines: principles, flow and data model

## Context

The conceptual core of the v2 architecture: why everything that runs on its own is a **routine**, which never executes (it creates a job), goes through **one gate** of rules and writes **events** that feed alerts. The terms here are the official ones on screen and in code. Rules and alerts in [regras-alertas.md](regras-alertas.md); execution, failures and phases in [operacao.md](operacao.md).

## Principles

1. **One single way to automate:** everything that runs without Hil clicking is a **routine**. There is no stray timer per subject.
2. **One single path to execute:** the routine never executes anything. It creates a **job** through the same flow as today (`requested → approved → running → done`). Per-agent permission, approval, fixed `cwd` and audit apply to everything.
3. **One single rule gate:** all of Hil's rules are evaluated at a single point, before the job exists.
4. **Events are the spine:** every step writes an event (append only, never altered). Alerts, panel and audit are **consumers** of these events.
5. **Data, not code:** routines, rules and notice destinations are rows in the database, editable on screen. Changing a time or a rule does not require a deploy.
6. **Closed vocabulary:** a routine's action is a type from the server's list, never a free-text command. A rule is of a known type, with validated parameters.
7. **Fixed and scripted:** whatever can be done with a deterministic script **does not use an agent**. An agent (which spends quota) only comes in when the task requires judgment; the routine declares which of the two it is.

## Glossary (official names)

| Name on screen | Name in code | What it is |
|--------------|----------------|---------|
| **Rotina** (Routine) | `routine` | the scheduling. "Cron" is just one trigger type |
| **Disparo** (Firing) | `routine_run` | each time a routine came due, whether it ran or not |
| **Regra de execução** (Execution rule) | `gate_rule` | what the gate checks before creating the job |
| **Evento** (Event) | `pipeline_event` | each recorded step |
| **Alerta** (Alert) | `alert` | an open problem, later resolved |
| **Canal** (Channel) | `channel` | bell, Telegram, e-mail |
| **Regra de aviso** (Notice rule) | `notify_rule` | when an alert goes to which channel |
| **Entrega** (Delivery) | `delivery` | the sending of an alert through a channel |
| **Tentativa** (Attempt) | `attempt` | a new execution after a failure |

## Flow (the "pipe")

```
tick (1 min) → due routines    → GATE   → job → runner → result
        │              │            │       │       │         │
        └──────────────┴────────────┴───────┴───────┴─────────┴──► pipeline_events
                                                                        │
                                                         notice rules (dedupe, severity)
                                                                        │
                                                       alerts (bell) + external channels
```

| Step | What happens | Event written |
|-------|----------------|----------------|
| Due | the `tick` finds routines whose trigger came due and that are not paused | `routine.due` |
| Gate | evaluates the routine's rules; decides `executar` (execute), `pedir aprovação` (ask for approval) or `pular` (skip) | `gate.passed`, `gate.queued`, `gate.skipped` (with the reason) |
| Job | creates the job through the agent permission path | `job.created` |
| Execution | the runner executes; the agent wrapper reports start, end and result | `run.started`, `run.succeeded`, `run.failed`, `run.timeout` |
| Notice | the notice rules look at the new events | `alert.raised`, `alert.resolved` |

**Single clock:** a 1-minute timer (`z-cockpit-tick`) reads the routines from the database. `task-cron` is gone (it became the `despachar_tarefas` action). The `runner` and `agent-runner` timers remain for now: they are executors of `approved` jobs, not subject clocks (see the implementation).

## Data model (new)

| Table | Role |
|--------|-------|
| `routines` | the routine: name, owner (agent or `servidor`), trigger (`cron`, `intervalo`, `evento`), expression, action type, action parameters (validated), rules (reference to the rule set), `enabled`, `paused_until`, `created_by` |
| `routine_runs` | each firing: routine, time, gate decision (+ reason), `job_id` when it created one, attempt number, final state |
| `pipeline_events` | spine: `ts`, `kind`, `routine_id`, `job_id`, `agent`, `severity`, `detail_json` (redacted). `INSERT` only; no route deletes or edits |
| `gate_rules` | execution rules chosen by Hil, per routine or global: type + parameters (see below) |
| `notify_rules` | notice rules (match severity, type, routine, agent, project; global default in code) |
| `channels` | channels registered by Hil: `sininho` (bell, always exists), Telegram, e-mail |
| `deliveries` | one send per alert and channel (unique per pair), with state, attempts and error |
| `alerts` | recreated: one alert per **transition**, with `fingerprint`, count, `first_at`, `last_at` and state (see Alerts) |

The current `events` table (incident/decision/note/alert per project) **remains** as the project diary. `pipeline_events` is something else: telemetry of the automation.
