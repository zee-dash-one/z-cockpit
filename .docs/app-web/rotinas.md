---
id: cockpit.web.rotinas
title: "Web app: Routines screen"
summary: "Screen #/rotinas: list, pipeline overview and the routine (forms, global rules, defaults), code, tests and API gaps the screen works around. Read when touching rotinas-view/ui."
kind: reference
tags: [web, app, rotinas, agendamento]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: Routines screen

## Context

Routines screen (plan 09, phase 3, first part): three pages (`#/rotinas`, `#/rotinas/pipe`, `#/rotinas/<id>`) in `views/rotinas.js`, with pure logic in `lib/routines-view.js` and UI in `lib/routines-ui.js`. Read when changing the screen or the routine form. Contract in `server/api_routines.py`; architecture in [../agendamento.md](../agendamento.md). Notifications in [notificacoes.md](notificacoes.md).

## Routines screen

Code: `lib/routines-view.js` (pure logic: states, texts, local validation, bodies, errors, calls), `lib/routines-ui.js` (forms and panels), `views/rotinas.js` (the three pages). Contract: `server/api_routines.py`. Tests: `test/routines-view.test.js` and `test/router.test.js`. The **Notificações** (Notifications) screen is in [notificacoes.md](notificacoes.md).

- **List** (`#/rotinas`): per routine, name (link), id, owner, summary, scripts with links to the catalog, state (active, paused, paused due to failures, disabled), trigger, action, next firing, last firing and result (icon+color+time, `status-ui.js`, no chips), gate decision and reason, and today's usage ("2 de 5 hoje" (2 of 5 today) with the limit of the `limite_dia` rule of the routine or the global one). Above the list: filters **Nome** (Name), **Id**, **Projeto** (Project) and **Status**. Name and id are text; project and status are lists. The project comes from `GET /api/knowledge/automation` (script catalog). Without a project it becomes the option `sem projeto`. The filter is kept in `sessionStorage` (`cockpit.rotinas.list`) and redraws the list in place. Example: name `radar`, project `huggin-radar` and status `desligada` leaves only `huggin-radar-coleta`. **Limpar filtros** (Clear filters) restores the whole list. Below: **Nova rotina** (New routine; collapsible), global rules, concurrency defaults (read only) and the **Como funciona** (How it works) guide.
- **Routine** (`#/rotinas/<id>`): summary, script chain, **Pausar/Retomar** (Pause/Resume; a pause due to failures calls for attention) and **Apagar** (Delete; confirm by typing the name); edit; execution rules (list, add, edit, remove); concurrency and resources; **firings** (state, gate decision and reason, attempt, failure type, linked job, result) and **pipeline timeline** grouped by firing (due, gate, job, run, result).
- **List and detail actions**: **Ativar** (Enable) and **Desativar** (Disable) change the scheduling and preserve the existing pause. **Retomar** releases an active routine that was paused. **Rodar agora** (Run now) requests a firing for the next available tick, keeps the next time and shows the firing number. The gate decides and the history shows the reason. Each action updates the screen.
- **Pipeline** (`#/rotinas/pipe`): last 500 events of all routines, filters by routine, type and severity (severity is filtered on the client, the API does not filter) and pagination of 25 (**Anterior/Próxima**, Previous/Next), without refetching on filter.
- **Closed vocabulary**: actions and rule types come from `GET routines/catalog`, and the parameter form is generated from the server's JSON Schema (integer with minimum and maximum, list, text, choice, nullable). A "not yet implemented" action appears disabled with the explanation; the `evento` trigger too. Without a catalog, a minimal copy applies (`CATALOG_FALLBACK`, only `despachar_tarefas`) with a notice. "Sem limite / livre / padrão global" (no limit / free / global default) is an explicit choice and goes as `null` (never omission); a nullable field starts in **Definir** (Set), not in **Livre** (Free).
- **Bodies**: `POST routines` carries all fields; `PATCH` only what changed (going back to the global default sends `null`; with no change nothing is sent); `PUT gate-rules` always carries `routine_id` (`null` = global), `kind`, complete `params` and `enabled`.
- **Local validation** mirrors the server (name, owner, action, 5-field cron with only digits and `* , - /`, interval 1..10080, time zone, attempts 0..3, waits 1..1440, timeout 1..1440, parameters by type, HH:MM window and start different from end, `recursos` with at least one limit). The server validates again and the **422** (`[{field, message}]`) appears below the field (`trigger.expr`, `action.params.max_jobs`, `params.inicio`...); a field the screen does not know goes to the general alert.
- **Writing**: only `hil` with a **local** session. It reads `auth/me`; without a session, in stub mode or with an account that is not the owner, the forms and buttons are disabled and the alert says to reactivate the password (`mcmds cockpit-senha`); the GET stays visible. Late 401/403 show the same alert and disable the form. Writes use `redirectOn401: false`. API text is always text (`h()`).
- **Empty state**: explains what a routine is, that the clock (`tick`) turns the routines on and, if there is a routine with a time overdue by more than 2 min, warns that the clock seems stopped.

### API gaps

- **Last tick**: there is no route or event for "tick ok" (only `tick.slow`). The stopped clock warning is inferred from the overdue `next_due_at`; with zero routines there is no way to tell a clock that is off from a clock with nothing to do.
- **Live concurrency**: `routines/settings` only brings the limits; there is no count of jobs running now. The screen shows the open firings (`routines/runs`, last 200) and the limits.
- **Today's usage**: computed on the client from `routines/runs` (`counted` and `local_day`, up to 500 firings); the routine returns neither the counter nor the limit in force.
- **Last result and next firing**: `next_due_at` comes from the routine; the last firing comes from `routines/runs` (limit 500, may be missing for an old, quiet routine).
- **List and detail actions**: **Ativar** and **Desativar** change the scheduling and preserve the existing pause. **Retomar** releases an active routine that was paused. **Rodar agora** requests a firing for the next available tick, keeps the next time and shows the firing number. The gate decides and the history shows the reason. Each action updates the screen.
- **Pipeline**: `pipeline-events` does not filter by severity and has no page cursor (only `since_id` and `limit` up to 500); filter and page belong to the client.
- **Global defaults** (`PUT routines/settings`): the screen only reads; editing was left out of this part.

## Display details

- **Routines, `so_avisar` rule**: the `severidade` parameter (`info|aviso|critico`, default `aviso`) comes out of the catalog JSON Schema as a list (same mechanism as the other rules; label "Severidade do aviso" (notice severity) and the effect of each option in `enumLabel`). The old rule `{}` appears without parameters and, on save, writes `{"severidade": "aviso"}`.
