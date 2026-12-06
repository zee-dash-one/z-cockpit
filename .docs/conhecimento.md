---
id: cockpit.conhecimento
title: Tiered knowledge
summary: "How docs branch into levels (L0 to L4) so each agent loads only what it needs: reading and writing guides, schema, zk CLI, API, management and decisions."
kind: index
tags: [conhecimento, docs, agentes, zk, mapa]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Tiered knowledge

## Context

Request from Hil (2026-12-06): documentation that branches like an index that funnels complexity, with context in each file and the path down to every detail, so every agent can filter and load only what it needs. Source of truth: the versioned Markdown in each repository's `.docs/`; the cockpit indexes and serves it (the database is a cache). Rollout: z-cockpit, then z-vault, then cubu_bot.

## The levels

| Level | Where | Budget | What it says |
| --- | --- | --- | --- |
| L0 | `AGENTS.md` | short | rules and the pointer to L1 |
| L1 | `.docs/INDEX.md` (root) | 4 KB | areas and when to read each one |
| L2 | area index (`kind: index`) | 4 KB | children and when to read each one |
| L3 | node (`guide`, `reference`, ...) | 12 KB | Context and sections |
| L4 | section (`id#âncora`, id#anchor) | 6 KB (warning) | a single subject |

## Children

| Node | When to read |
| --- | --- |
| [Reading guide](conhecimento/consumo.md) | **every agent, before opening docs**: navigate while spending little context |
| [Writing](conhecimento/escrita.md) | when creating, editing or converting a doc |
| [Schema](conhecimento/esquema.md) | front matter, ids, tags, budgets, `zk validate` codes |
| [Tools](conhecimento/ferramentas.md) | `zk` CLI, `_index.json`, collector, read routes, database |
| [Graphify](conhecimento/graphify.md) | installation, generation and queries of the local graph of code and documentation |
| [Management](conhecimento/gestao.md) | create, change, delete and move from the screen: request, approval, `docs_write` runner (phase 2, server ready) |
| [Decisions](conhecimento/decisoes.md) | why it is this way and where the design deviated from the request |
| [How quotas are calculated](conhecimento/cotas-calculo.md) | sources, precedence, percentages, severity, windows, accounts, rate limiting, Codex, OpenCode, Grok, 9router, detector, config |
