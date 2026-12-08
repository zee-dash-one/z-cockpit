---
id: cockpit.web.atribuir-tarefa
title: "Web app: assign task"
summary: "Task assignment menu and modal (assigned_to) with optional run request; lib/assign-ui.js and task-templates.js. Read when touching task assignment or dispatch."
kind: reference
tags: [web, app, tarefas, atribuir]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: assign task

## Context

Assign an assignee to a task from the **Mais** (More) menu (**Tarefas** (Tasks), **Portfólio** (Portfolio), **Agentes** (Agents)) and, optionally, request the run in the same modal; it never approves. Code in `lib/assign-ui.js` and `lib/task-templates.js`. Read when changing the modal or the link with jobs. Endpoints in [endpoints.md](endpoints.md).

## Assign task

The menu only **saves the assignee** (`assigned_to`). The modal can also, optionally, request the run (below); it never approves. Code in `lib/assign-ui.js` and `lib/task-templates.js`.

- **Inline menu** (`agentMenu`): `<details class="app-menu">` with the agents (runnable + active ones from `GET /api/agents`, no duplicates), the last chosen one first (`sessionStorage` `cockpit.assign.last`), **Ninguém** (Nobody) at the end. Clicking outside closes it; clicking the trigger of another menu closes the previous one and opens the new one in the same click; Esc closes the active level and returns focus (`lib/menu-dismiss.js`). One click does `PATCH tasks/{id}` with `{ assigned_to }` (or `null`), without confirmation. It lives in Tasks (**Responsável** (Assignee) column and **Mais** menu) and in the agent detail (tasks with `assigned_to=<agente>`).
- **Short modal** (`assignDialog`): on the project card and summary (Portfolio) and on the agent card (Agents). Existing open task (`PATCH`) or a new one from a text template (`POST tasks` with `assigned_to`). The templates are task text (data), never a job payload.
- **Request run (modal only)**: checkbox **Também pedir execução agora (vai para a fila de aprovação)** (Also request a run now (goes to the approval queue)), **unchecked** by default; appears only when the chosen agent is runnable (`claude, codex, gemini, opencode, agy`). When checked, it shows the **Peso** (Weight) selector (leve (light) = `light`, pesado (heavy) = `heavy`). After saving the task, `POST tasks/{id}/dispatch` with `{ agent, tier }` and nothing else. Success: notice "Pedido enviado. Aprove em Agentes › Fila." ("Request sent. Approve it in Agents › Queue.") with link `#/agentes/fila`; the job is born `requested` ("aguarda aprovação", awaiting approval) and only the queue approves it, with the existing dialog. Error: alert with the server message, saying that the assignment already saved stays. There is no **executar** (run) button outside the modal.
- Without a session, the write goes to login with `?next=` (behavior of `api()`).
