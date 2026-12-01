---
id: cockpit.modelo-dados
title: "Cockpit data model"
summary: "Index of the data model (SQLite): append-only principle, tables, derivation, retention and backup. Read when touching the schema or looking for what a table stores."
kind: index
tags: [modelo-dados, banco, sqlite, mapa]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Data model

## Context

Database: `/opt/data/z-cockpit/cockpit.db`, SQLite with WAL. DDL in [`../db/schema.sql`](../db/schema.sql). This file holds the principle and the map; the tables are in the children, grouped by subject.

## Principle

**Append-only for observation, current state derived.** `checks`, `deploys`, `agent_runs`, `quotas` only grow. The current situation is the last row per key. History comes for free and the database can be rebuilt from the events.

## Map

| Node | Contents | When to read |
| --- | --- | --- |
| [tabelas.md](modelo-dados/tabelas.md) | core, append-only observation, databases, vault, actions and history | to know what each base table stores |
| [rotinas-alertas.md](modelo-dados/rotinas-alertas.md) | routines, gate, events, alerts, channels and deliveries | when touching scheduling |
| [conhecimento-derivacao.md](modelo-dados/conhecimento-derivacao.md) | knowledge tables and values derived in the API | when reading current state or the docs index |
| [retencao.md](modelo-dados/retencao.md) | retention by data type, collector tables, backup | when touching cleanup or backup |

## How to read just one part

```sh
python3 zk show cockpit.modelo-dados.tabelas --toc
python3 zk show cockpit.modelo-dados.tabelas#core
```
