---
id: cockpit.cerebro-tipos-de-tarefa
title: "Task types: simple, complex and recurring"
summary: "Three task types: simple, complex (subtasks in sequence, one at a time) and recurring (linked to a cron routine). Read when creating a task, splitting big work or scheduling."
kind: decision
tags: [cerebro, tarefas, subtarefas, recorrentes, rotinas, cron]
parent: cockpit.cerebro
status: stable
updated: 2026-12-28
---

# Task types: simple, complex and recurring

## Context

Hil's decision on 2026-12-12: the cockpit is the single place for work and scheduling. Every task is of one of three types, and the **Tarefas** (Tasks) screen has one tab for each (`#/tarefas`, `#/tarefas/complexas`, `#/tarefas/recorrentes`). The field is `tasks.kind`; the default is `tarefa`, so everything that already existed remains simple.

## The three types

| Type (`kind`) | What it is | How it ends |
| --- | --- | --- |
| `tarefa` | Work with a beginning and an end. It is the default. | Whoever does it marks it `feita`. |
| `complexa` | Big work split into **subtasks done in sequence, one at a time**. The complex task is not executed: the subtasks are what execute. | On its own: it becomes `feita` when all subtasks are `feita` (the `descartada` ones do not count). |
| `recorrente` | Work that repeats. It stays linked to a **routine** (the server's central cron) by name. | Never ends: the routine fires it each time. |

## Subtasks (complex task)

- Create: `POST /api/tasks` with `parent` = code of the complex task. The parent becomes `complexa` on the first subtask.
- Attach an existing task: `PATCH /api/tasks/{id}` with `parent` = code of the parent. Only a simple task, without subtasks, of the same scope. The current code remains. `depends_on` does not change: the order of the chain stays in the dependencies, and parallel branches do not become a single queue. Refusal: parent `feita` or `descartada` (409); a subtask as parent, a complex or recurring task or one with children (422). No reparenting: a task that is already a subtask gives 409.
- **One level only:** a subtask has no subtasks, and a recurring task does not receive subtasks.
- **Code and order:** on `POST`, the code is `<mãe>.NN` (parent code; `S-05.01`, `S-05.02`...) and each new subtask depends on the previous one (`depends_on`), so it only starts when the previous one is `feita`. On the attach `PATCH`, the current code and `depends_on` stay. Automatic dispatch (`despachar_tarefas`) already respects `depends_on`; manual dispatch of a blocked subtask gives 409.
- **The parent is not dispatched:** `POST /api/tasks/{id}/dispatch` on a complex one gives 409 and says which is the next subtask.
- **Parent state, derived from the children:** all done = `feita`; any `em_andamento` or `feita` = `em_andamento`; otherwise `aberta`. A parent that is `proposta` or `descartada` does not change.
- **Reading:** the complex task carries `progress` (`total`, `done`, `next`) and `subtasks` (in order).
- A parent already closed (`feita` or `descartada`) does not receive a new subtask (409).

## Recurring tasks and routines

- Create: `kind: "recorrente"` and, if the routine already exists, `routine` = its name. It can be linked later: `PATCH` with `routine`; empty unlinks.
- The routine is the clock (cron or interval), created on the **Rotinas** (Routines) screen only by Hil. The task only points to it. Reading carries `routine` (name, whether it is active and the trigger).
- Automatic dispatch **ignores** complex and recurring tasks; it picks only simple tasks (and ready subtasks).
- What is missing for the routine to actually fire the recurring task, and for fixed scripts to come in as routines, is in the complex task **Centralizar o cron nas rotinas do cockpit** (Centralize the cron in the cockpit routines; S-NN, in the cockpit).

## What an agent does

- Big work: propose **a complex task with subtasks**, not one huge task. An agent's proposal is still born as `proposta` and only Hil approves it.
- Something that needs to repeat: propose a recurring task and state the desired routine in the text. A routine is created only by Hil; the agent schedules nothing on its own.
- Before starting a subtask, check that the previous one is `feita`. If it is not, do not start.
