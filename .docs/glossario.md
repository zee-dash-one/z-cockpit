---
id: cockpit.glossario
title: "Cockpit glossary"
summary: "Official terms used in the agent rules and on screen: grant, proposal, small adjustment, change record, PRD, node, levels. Read when a term in the rules is ambiguous."
kind: reference
tags: [glossario, termos, agentes]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Cockpit glossary

## Context

Terms used in the agent rules and on screen; when a term appears in the rules, its meaning is the one in this file. Small doc: read the whole table or only the row you need. To find a term: `python3 zk find --q "grant"`.

## How to read only a part

```sh
python3 zk show cockpit.glossario --toc
python3 zk show cockpit.glossario#terms
```

## Terms

Terms used in the agent rules and on screen. When a term appears in the rules, its meaning is the one in this file. The screens are in Portuguese, so the on-screen term follows in parentheses.

| Term | Meaning |
| --- | --- |
| **Cockpit** | the shared brain: tasks, decisions, project memory, server health and schedules. |
| **Hil** | owner of everything. Every permission belongs to Hil first. |
| **hil / melchior** | the same person in two places: `hil` is the human user in the cockpit (login, local session, approval); `melchior` is the operating system user (owner of the repositories). "Only `melchior` approves jobs" in the rules means: only `hil`, with their own local session in the cockpit. |
| **Agent** (agente) | a registered agent, with its own token and its own SSH key. |
| **Grant** (concessão) | permission given by Hil to an agent. It can be per project, for all projects or for the server. It can be revoked. |
| **Action** (ação) | what the grant allows: **creating**, **completing** or **editing** tasks. |
| **Server task** (tarefa de servidor) | generic host task (e.g. rotate a backup, renew a certificate). It does not belong to a project. |
| **Project task** (tarefa de projeto) | task inside a project. It stays within that project's scope. |
| **Proposal** (proposta) | task suggested by an agent without the create action. It becomes a task only after Hil's approval. |
| **Small adjustment** (ajuste pequeno) | change that does not touch security, data, how services run or access (e.g. CSS, text, plans, tests). It does not require a task. |
| **Change record** (registro de mudança) | entry in the project's memory, made after a merge to `main`, a relevant push, staging or production. |
| **Summary** (resumo) | condensation of the oldest records, made by the agent that completed the task, when the project goes over 30 full records. |
| **PRD** | product document: a doc in `.docs/` with the `prd` tag. Its history is the git history; its state is the `status` in the header. |
| **`.docs/`** | versioned technical documentation of each repo, organized in levels; it is the source of truth for knowledge (the cockpit only indexes it). It is not a PRD. See [conhecimento.md](conhecimento.md). |
| **Node** (nó) | a file in `.docs/` with front matter (`id`, `summary`, `parent`...). It starts with `## Context` (`## Contexto` in the repositories documented in Portuguese). |
| **Levels (L0–L4)** (níveis) | `AGENTS.md` → `.docs/INDEX.md` → area index → node → section. Each level says what is below it and when to read it. |
| **Decision (ADR)** (decisão) | recorded technical decision, with project and date. |
| **Schedule** (agendamento) | periodic execution, always through the cockpit, run by z-cron. |
| **Alert** (alerta) | notice of a schedule failure, shown in the portal's bell. |
| **Server health** (saúde do servidor) | state of services, containers, certificates, backups, quotas and databases, read by the collectors. |
