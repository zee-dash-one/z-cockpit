---
id: cockpit.cerebro
title: "Task and decision brain"
summary: "Central record of tasks, decisions, agent permissions, change log and project access. Read before touching tasks, agent grants or the AGENTS.md rule of the projects."
kind: decision
tags: [cerebro, tarefas, agentes, permissoes, decisoes]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Task and decision brain

## Context

z-cockpit becomes the central record of the projects' tasks and the shared brain of the agents. Before implementing something directly in a project folder, the agent consults the cockpit.

Decisions taken by Hil on 2026-12-01. Items marked **pending** do not have a closed design yet.

**TL;DR:** the cockpit is the single source of truth for tasks; agents consult it before editing and only write with a grant from Hil. Detail: [principles](#principles), [permissions](#write-permissions), [flow](#write-flow), [change log](#change-log-per-project), [access](#agent-access-to-the-projects), [project rule](#rule-that-goes-into-each-projects-agentsmd).

## Principles

For development and review, consult the [agent engineering standard](engenharia-agentes.md).

- **The cockpit rules.** The source of tasks is the database. There is no other source.
- **Consult before implementing.** Each project `AGENTS.md` tells the agent to consult the cockpit before editing the folder. It is a mandatory instruction, not a suggestion.
- **Hil is the one who writes.** Agents write only with a granted permission, and the permission can be per project or for all projects.

## What the brain keeps

| Part | Content | Who writes |
| --- | --- | --- |
| Tasks | title, project, status, priority, dependencies, checklist | Hil; agent with permission |
| Decisions / ADRs | decision, context, project, date, replaced by | Hil; agent with permission |

| Server health | state of the projects' services, containers, certificates, backups, quotas and databases | cockpit collectors (Hil does not edit) |

Decision of 2026-12-01: the server's own health **goes into** the brain. The cockpit is the brain of the server and of the projects, so agents consult the host state before acting on it. The repos' `.docs/` remain auxiliary and do not go in.

## Consultation by the agent

- Read API with **its own token per agent**, revocable. The token stays outside the repo.
- Read endpoints: list tasks by project and status, read a task, read the project's decisions.
- Without a token, nothing is read. The tokens enter the same authentication mechanism still pending (see [seguranca.md](seguranca.md)).

## Write permissions

Two levels, both exist:

1. **Per-project agent**: can create and change tasks of only one project.
2. **All-projects agent**: can create and change tasks in any project.

Granting and revoking are done on the screen. Any agent write without a grant is refused.

**General rule (decided by Hil on 2026-12-01):** all permissions belong to Hil, first. Agents only receive a grant and can lose the grant, at any time, by Hil's decision.

**Separate actions.** Each grant says which actions it allows: **criar** (create), **concluir** (complete) and **editar** (edit). An agent can, for example, complete tasks without being able to create others.

**Default:** an agent is born **without** permission to create. You can grant it later, per project or for all.

**In the database (`agent_grants`):** `scope` = `projetos` (with the `project_id` of one project, or empty for all) or `servidor`; `actions` = JSON list with `criar`, `concluir` and `editar`. Granting for all projects does not give access to the server. The agent queries its own actions at `GET /api/agent/context`.

## Write flow

- Hil's write: applies immediately.
- An agent changes task status within its grant. `editar` allows opening a proposal and other active statuses. `concluir` allows marking a task done or discarded.

**Creating a task (corrects the earlier decision of 2026-12-01):** an agent without the create action only generates a **proposal**. An agent with the create action can create the task **automatically**, without prior approval. Completing and editing follow the grant. With `editar`, the agent also dispatches the task and decides its agent run (2026-12-31).

## Rule in the projects

Each project `AGENTS.md` gains the rule:

> Before editing any file of this project, consult the tasks and decisions in z-cockpit. Hil's request is the approval: use the existing task or create one, do the work and mark it `feita`. One task per request; no new tasks for leftovers or for Hil. (Changed by Hil on 2026-12-31.)

**Small adjustment (decided on 2026-12-01):** does not require a task. A small adjustment is one that does **not** touch security, data, the operation of services or access. Examples: CSS, text, plan files, tests, auxiliary documentation.

## Relation with other documents

- The cockpit's own technical decisions remain in [arquitetura.md](arquitetura.md) and [modelo-dados.md](modelo-dados.md).
- The data model gains the tables for agents, grants, tasks and task events.
- Task types (simple, complex with subtasks in sequence, recurring linked to a routine): [cerebro-tipos-de-tarefa.md](cerebro-tipos-de-tarefa.md).
- Dispatch prompts (the text the agent receives with the task, editable; the Prompts tab of **Tarefas** (Tasks) lists those of all projects): [prompts-despacho.md](prompts-despacho.md).

## Change log per project

Each project keeps what changed in it, so that the next agent knows what has already been done before editing.

Decisions of 2026-12-01:

- **Trigger:** rule in each project's `AGENTS.md`. After a merge into `main`, a relevant push, or a publication to staging or prod, the agent records the change in the cockpit.
- **Format:** fixed fields: date, environment (`repo`, `homol`, `prod`), type (`merge`, `push`, `deploy`, `outro`), reference (commit or tag), what changed, why, main files, how it was verified, and what was left pending. Who recorded it is also saved.
- **Rolling summary:** when a project exceeds 30 full records, the **agent that completed the task** that caused the change generates the summary of the oldest ones. The recent ones stay full. The summary keeps the period and the number of records covered.
- **Where it lives:** only in the cockpit, in the `project_changes` table and in `project_memory_summaries`. Nothing goes to the repos, because the `z-cockpit` repo is public and the projects may not be.

Limit of **30 full records** confirmed by Hil.

The read API for this log is part of the same agent query API (token per agent).

## Agent access to the projects

Each project keeps where the repository is and how to access it. The key belongs to the agent, not to the project.

Decisions of 2026-12-01:

- **Project (`project_access`):** local path on the server, `origin` URL (empty when there is no remote), reference branch (`default_branch`, default `main`, not the current branch) and whether it is git. Projects without a remote or that are not git are recorded as such.
- **Key (`agents.ssh_key_ref`):** one key per agent. The keys already exist in `~/.ssh` (`claude`, `codex`, `gemini`, `opencode`, `malice`). Permission to use it in each project comes from the agent's grant.
- **Database:** keeps only the **name** of the key. The material stays in the user's `ssh-agent`. When the vault exists (phase 2), the name will point to the secret there.
- **Use:** the agent runs as the user that already has the key loaded. The API delivers path, remote and key name. Never the material.


## Product documents

- **PRD and specifications** are docs in each project's `.docs/`, with the `prd` tag in the header (single source of truth, decision of 2026-12-09). The history is git's; the state is the header's `status`. The `project_docs` table was discarded.
- Read and edit on the **Conhecimento** (Knowledge) screen; the PRDs screen lists each project's PRDs and the agent context brings `prds`.

## Rule that goes into each project's AGENTS.md

Proposed text, for approval before any commit in each repo:

> ## Brain (z-cockpit)
>
> Before editing any file of this project:
>
> 1. Consult z-cockpit: open tasks, decisions and the current PRD of this project.
> 2. Check your grant for this project: whether you can create, complete or edit tasks.
> 3. If the change touches security, data, the operation of services or access, it needs a task. If you have the create action, create the task; if not, propose it.
> 4. A small adjustment (style, text, plans, tests, auxiliary documentation) does not need a task.
> 5. After a relevant change (merge into main, push, staging or production), record it in z-cockpit. If the project exceeds 30 full records, summarize the oldest.
>
> Without consulting z-cockpit, do not edit.

## Task scope

- **Server task:** generic to the host, without a project. E.g.: rotate backup, renew certificate.
- **Project task:** within the scope of a project. Appears only in that project's context.

The separation serves to organize and to show where the work is happening. Terms defined in [glossario.md](glossario.md).
