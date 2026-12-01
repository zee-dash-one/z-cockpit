---
id: cockpit.seguranca
title: "Cockpit security"
summary: "Index of cockpit security: internal access, roles, authentication, job approval, routines and alerts, secrets. Read before touching access, permissions or execution."
kind: index
tags: [seguranca, mapa, auth, jobs]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Security

## Context

Premise: **internal** access (LAN and Tailscale), behind the current TLS. This lowers the risk but does not license naivety: the cockpit approves command execution. This file is the index; the text of the rules is in the children below. Read the child for your subject, not all of them.

## Map

| Node | What it holds | When to read |
| --- | --- | --- |
| [base.md](seguranca/base.md) | surface, user and file permissions, roles, writes coming from the UI | to know who accesses what and what the service exposes |
| [autenticacao.md](seguranca/autenticacao.md) | principal, providers, CSRF, action per route, grants, user CLI, pending items | when touching login, tokens or route permissions |
| [execucao.md](seguranca/execucao.md) | job approval and execution, per-agent permission, producer token, jobs and runner | when touching jobs, runner or approval |
| [rotinas-alertas.md](seguranca/rotinas-alertas.md) | routines and gate, alerts, channels, deliveries, closed gaps | when touching routines, rules or notices |
| [segredos.md](seguranca/segredos.md) | 9router, secrets, audit, other projects' databases, vault, what not to do | when handling keys, external databases or exposure |

## How to read only one part

Do not load all five nodes. Look at the map and ask for the section:

```sh
python3 zk show cockpit.seguranca.autenticacao --toc
python3 zk show cockpit.seguranca.autenticacao#csrf
```
