---
id: cockpit.api
title: "z-cockpit API"
summary: "Index of the cockpit HTTP API reference (v0.1): authentication, tasks, jobs, agents, routines, alerts, infra, knowledge, vault and errors. Read to find the route and open only the right child."
kind: index
tags: [api, mapa, rotas, referencia]
parent: cockpit
status: stable
updated: 2026-12-28
---

# z-cockpit API

## Context

Cockpit HTTP API (`uvicorn server.app:app` on `127.0.0.1:9090`, behind nginx at `/cockpit/api/…`), everything in JSON, dates in UTC ISO 8601. Status, external access and authentication are in [access](api/acesso.md). Each child has a TL;DR with the routes it covers; common error codes are in [errors](api/erros.md). Interactive documentation: `http://127.0.0.1:9090/docs` (FastAPI OpenAPI).

## Map

| Node | What it has | When to read |
| --- | --- | --- |
| [access](api/acesso.md) | v0.1 status, external access, login, token, 401/403/429 | before any write call |
| [projects](api/projetos.md) | health, today, projects, layout, changes, PRDs | when reading project data |
| [tasks](api/tarefas.md) | CRUD, approve, dispatch | when creating or dispatching a task |
| [agents](api/agentes.md) | agent context, agents, grants, runs | when dealing with agent permissions |
| [execution permission](api/permissao-execucao.md) | run-grant and dispatch evaluation | when changing automatic approval |
| [jobs](api/jobs.md) | create, read, approve and reject jobs | when creating or approving a job |
| [routines](api/rotinas.md) | routines, rule gate, events | when creating or changing a routine |
| [alerts](api/alertas.md) | alerts, channels, deliveries, notify rules | when changing an alert or channel |
| [collection](api/coleta.md) | sync, collection status, RAG rules | when requesting collection or reading a signal |
| [settings](api/configuracoes.md) | project PATCH, layout, warning threshold bands | when changing thresholds |
| [databases](api/bancos.md) | monitored SQLite databases | when changing `/api/databases` |
| [network](api/rede.md) | network, targets, traffic, Turbo Watcher | when changing `/api/network` |
| [infra](api/infra.md) | infra, live CPU, summary, incidents | when consuming `/api/infra*`, `/api/events` |
| [knowledge](api/conhecimento.md) | tree, search, docs by section and management (validate, propose, approve) | when reading the base through the API or building the editing screen |
| [vault](api/cofre.md) | secret metadata and reveal | when changing secrets |
| [errors](api/erros.md) | error codes, planned routes | when interpreting an error |

## Request just one section

```sh
python3 zk show cockpit.api.jobs --toc                       # map of sections and tokens
python3 zk show cockpit.api.cofre --section "segredos-cofre-zvault-fase-3"
python3 zk find --q "dispatch" --sections                   # find the section by word
```

Related contracts: [seguranca.md](seguranca.md), [agendamento.md](agendamento.md), [modelo-dados.md](modelo-dados.md).
