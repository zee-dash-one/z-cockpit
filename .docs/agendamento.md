---
id: cockpit.agendamento
title: "Routines, rules and alerts"
summary: "Index of cockpit automation: routines, rule gate, events, alerts, channels and deliveries. Read when touching anything that runs without Hil clicking."
kind: index
tags: [agendamento, rotinas, alertas, mapa]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Routines, rules and alerts

## Context

Central automation system: one clock, a rule gate that Hil chooses, events and alerts. It is enabled (`z-cockpit-tick` and `z-cockpit-notify`). The **Rotinas** (Routines) screen shows the routines registered on the server.

## Map

| Node | What it holds | When to read |
| --- | --- | --- |
| [desenho.md](agendamento/desenho.md) | principles, glossary, flow (the pipe), tables | before any change to routines |
| [regras-alertas.md](agendamento/regras-alertas.md) | gate rules, alerts, severity, catalog, approved routines | when creating a rule, alert or channel |
| [operacao.md](agendamento/operacao.md) | agent contract, failures, retention, screens, resources, git, security | when operating or extending |
| [catalogo.md](agendamento/catalogo.md) | lookup by routine, script or project, paths and calls | when locating automations and gaps |
| [nucleo.md](agendamento/nucleo.md) | behavior of the clock, the gate and dispatch | when touching `routines.py`, `gate.py` |
| [motor-alertas.md](agendamento/motor-alertas.md) | alerts, detectors, deliveries, quota, disk and deploys | when touching `alerts.py`, `notify.py` |

Route contract in [api.md](api.md), guarantees in [seguranca.md](seguranca.md), tables in [modelo-dados.md](modelo-dados.md).

## Pending items and Hil's decisions

- Unusual vault access: what counts as "unusual" and where the audit comes from.
- `so_avisar` after "Ciente" (Acknowledge): today it stays silent; the alternative is for each firing to reopen.
