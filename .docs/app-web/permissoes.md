---
id: cockpit.web.permissoes
title: "Web app: agent permissions panel"
summary: "Permissions panel on the agent page (#/agentes/agente/<agente>): run-grant-view, reads and writes. Read when touching the panel or run-grant."
kind: reference
tags: [web, app, agentes, permissoes]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: agent permissions panel

## Context

**Permissões** (Permissions) panel of the agent detail page (task 40, phase 4), in `lib/run-grant-view.js`, wired into `views/agentes.js`. Read when changing the panel or the run-grant flow in the front end. Contract in `server/api_run_grants.py` and summary in [../api.md](../api.md); security rules in [../seguranca.md](../seguranca.md).

## Agent permissions panel

**Permissões** panel on the agent page (`#/agentes/agente/<agente>`), in `lib/run-grant-view.js`, wired in `views/agentes.js` (the agent loader also fetches `GET agents/{agente}/run-grant` and `GET auth/me`). Contract: `server/api_run_grants.py`, summary in `api.md`.

- **Current state**: "não roda sozinho" (does not run on its own; no permission, default), "permissão sem execução automática" (permission without automatic execution), "permissão vencida" (permission expired) or "roda sozinho" (runs on its own; with the fields in Portuguese; "sem nenhum limite" (no limit at all) when it is total freedom). Shows today's usage (`used_today`, "3 de 5 hoje" (3 of 5 today) or "sem limite" (no limit)), who granted it and when, and the history (up to 10 lines). Style from `status-ui.js` (`flowState`, icon+color), no chips.
- **Form** (always the six fields in the `PUT`, `null` = no limit): **Pode rodar sozinho** (Can run on its own; off by default when there is no permission); **Peso** (Weight; any, or the checked ones); **Repositórios** (Repositories; any, or a list, one per line); **Limite por dia** (Daily limit; no limit, or integer 1 to 10000); **Validade** (Validity; until revoked, or date and time in the browser time zone, converted to UTC); **Liberar tarefas sensíveis** (Allow sensitive tasks; off). Each limit has the explicit choice "qualquer / sem limite / até revogar" (any / no limit / until revoked). Total freedom is allowed.
- **Warnings** (only when **Pode rodar sozinho** is on): `allow_sensitive` on and total freedom (everything `null`) show a visible alert before saving.
- **Local validation** before the `PUT` (empty list, invalid slug, integer outside 1..10000, date missing or in the past). The server validates again; **422** (`detail = [{field, message}]`) appears below the field, in Portuguese.
- **Revogar** (Revoke) (`DELETE`) asks for confirmation (`confirmDialog`, danger). 404 ("sem permissão vigente", no active permission) counts as already revoked.
- **401/403**: `PUT`/`DELETE` are only valid for `hil` with a `local` session. The panel reads `auth/me`: without a session, in `stub` mode or with an account that is not the owner, the form and the **Revogar** button are disabled and an alert says to reactivate the cockpit password (`mcmds cockpit-senha`); the current state stays visible (the `GET` is open). If the server refuses (401/403) after loading, the same alert appears and the form is disabled. The calls use `redirectOn401: false` so the notice appears on screen instead of going to login.
- **Como funciona** (How it works) guide: collapsible, static text (`GUIDE`).
- Tests: `test/run-grant-view.test.js` (`PUT` body, validation, warnings, 401/403/422, revocation, disabled panel, hostile text).
