---
id: cockpit
title: z-cockpit documentation
summary: "Map (L1) of the cockpit's technical documentation: areas, what each one covers and when to read it. Go down one level at a time; never load the whole folder."
kind: index
tags: [mapa, cockpit]
status: stable
updated: 2026-12-29
---

# z-cockpit documentation

## Context

Documentation map (level L1): each line says what is there and **when to read it**. Go down only as far as the task needs, one level at a time: area (L2) → document (L3) → section (L4). Before opening any doc, read the [reading guide](conhecimento/consumo.md); to write or convert one, the [writing guide](conhecimento/escrita.md).

Example: for the task "change the Notifications screen" → `zk show cockpit.web --toc` (area index) → `zk show cockpit.web.notificacoes` (just that node). To find a subject (the search also looks at the body; use it instead of `grep -r`): `zk find --q "routine heartbeat"` → `zk show <id> --toc` → `zk show <id> --section <anchor>`. The docs are in English: search with English words. File names, ids and tags stayed in Portuguese, because code and other repositories point to them. Command: `python3 /data/git/z-one/z-cockpit/zk` (see `--help`).

## Areas

| Area (id) | When to read |
| --- | --- |
| [Knowledge](conhecimento.md) (`cockpit.conhecimento`) | when reading, writing or converting docs; `zk` CLI, `_index.json`, `/api/knowledge` routes |
| [Product](visoes.md) (`cockpit.visoes`) · [brain](cerebro.md) · [glossary](glossario.md) | what the cockpit is, its views, agent tasks and decisions, official terms |
| [Architecture](arquitetura.md) (`cockpit.arquitetura`) · [data model](modelo-dados.md) · [databases](bancos.md) · [infra and network](infra-rede.md) | components and flows, tables and retention, SQLite databases per project, network and InfraPulse |
| [API](api.md) (`cockpit.api`) | endpoint, payload or error code (16 children by topic: use `--toc`) |
| [Security](seguranca.md) (`cockpit.seguranca`) · [vault](cofre.md) (`cockpit.cofre`) | authentication, approval, job allowlist; secrets, `zvault`, reveal |
| [Automation](agendamento.md) (`cockpit.agendamento`) | routines, rule gate, events, alerts, channels and deliveries |
| [Single source of truth](fonte-unica.md) (`cockpit.fonte-unica`) | rule: each data item has one source; defined sources and copies to remove. Read it before creating a list, constant, table or screen with data that already exists |
| [Interface](design.md) (`cockpit.design`) · [web app](app-web.md) (`cockpit.web`) · [zui](zui.md) (`cockpit.zui`) | visual shell, design system PRD; screens and `lib/*`; framework and z-orbit |
| [OpenCode quotas](opencode-quotas.md) (`cockpit.opencode-quotas`) | research and model of agent quotas |
| [How quotas are calculated](conhecimento/cotas-calculo.md) (`cockpit.conhecimento.cotas-calculo`) | sources, precedence, percentages, severity, windows, accounts, rate limiting, Codex, OpenCode, Grok, 9router, detector, config |
| [Grok quotas](grok-quotas.md) (`cockpit.grok-quotas`) | Grok Build plan limit in the Quotas tab |
| [AGY quotas](agy-quotas.md) (`cockpit.agy-quotas`) | Antigravity account usage in the Quotas tab, and rollout |
| [Claude Code quotas](claude-quotas.md) (`cockpit.claude-quotas`) | source of the subscription windows, collection contract and limits of the reading |
| [Codex quotas](codex-quotas.md) (`cockpit.codex-quotas`) | official source of the account windows, path to the screen, local caps and cadence |
