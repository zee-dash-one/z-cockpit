---
id: cockpit.seguranca.autenticacao
title: "Security: authentication and authorization"
summary: "How the principal is decided, human providers, CSRF, action required per route, default grants, user CLI and pending items. Read when touching login, agent tokens or route permissions."
kind: reference
tags: [seguranca, auth, csrf, concessoes]
parent: cockpit.seguranca
status: stable
updated: 2026-12-28
---

# Security: authentication and authorization

## Context

Authentication and authorization are implemented in `server/auth/`: every write route goes through `require_principal`. Status: implemented, with pending items at the end. Ask for the section only: `zk show cockpit.seguranca.autenticacao#csrf`. Roles in [base.md](base.md).

## Overview

Code in `server/auth/`. Every write route goes through `require_principal`, which returns an immutable `Principal` (`kind` human|agent, `id`, `display`, `via`).

## How the principal is decided

1. **Did `Authorization: Bearer` come?** Then only the agent token (`zc_...`) counts: sha256 compared with `agents.token_hash` (`hmac.compare_digest`); revoked agent, tampered token, with a space or NUL: **401**. An invalid Bearer **never** falls back to the cookie. If an `X-Actor` different from the token's slug comes: **403**. The recorded author is the token's slug. This applies in any mode.
2. **Otherwise, the human provider** chosen by `COCKPIT_AUTH_MODE`.
3. No principal: **401**. Principal without permission: **403** with the missing action and scope.

Grants are read from the database **on every request**: revoking a grant (or the agent) takes effect on the next request.

## Human providers (pluggable)

`HumanAuthProvider` interface (`server/auth/base.py`): `name`, `authenticate(request)`, `login(...)`, `logout(...)`, `needs_csrf`.

| `COCKPIT_AUTH_MODE` | What it is |
| --- | --- |
| `local` (default) | user and password. scrypt (n=2^15, r=8, p=1, 16-byte salt, constant-time comparison, NFKC). Tables `users`, `sessions` and `login_attempts`. Cookie `zc_session`: `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/cockpit/`, sliding validity of 12h, absolute cap of 7 days; only the token's sha256 is stored in the database. Login rate limit in the database: 5 failures per user and per IP every 15 min (the 6th attempt is blocked even with the right password, 429). Generic error (does not reveal whether the user exists). A password above 1024 bytes is refused before scrypt. Login always issues a new token and revokes the old session sent in the cookie (no fixation). |
| `stub` | **tests and development only, it is not authentication**: the human is whatever comes in `X-Actor` (default `hil`). The service **refuses to start** without `COCKPIT_AUTH_STUB_ACK=i-know-this-is-insecure`. |
| `oidc` | skeleton (`server/auth/oidc.py`): raises `NotImplementedError` at startup. Marks the swap point. |

`COCKPIT_AUTH_READS`: `open` (default; anonymous GET, because another agent's shell reads the API without login) or `required` (every GET requires a session or Bearer; only `/api/health` stays open). An invalid value prevents startup.

The `X-Actor` header only counts in `stub`; in `local` it is ignored (except for the comparison with the agent token's slug).

## How to swap the provider (OIDC, passkeys)

1. Implement `HumanAuthProvider` (see the docstring of `server/auth/oidc.py`): `login` validates the external flow and opens a row in `sessions` (same cookie, expiry and revocation); `authenticate` returns `Principal(kind="human", id=<usuário do cockpit>, via="oidc")`.
2. Register: `register_provider("oidc", MinhaClasse)` and `COCKPIT_AUTH_MODE=oidc`.
3. Nothing else changes: routes and authorization only see `Principal`. Only the id `hil` has owner power (`server/auth/principal.py:OWNER_ID`).

## CSRF

A write with a cookie requires `Origin` (or, without it, `Referer`) with the same host as the request (`X-Forwarded-Host` or `Host`, default port normalized). Without both, `Origin: null` or another host: **403**. It also applies to login and logout. With Bearer there is no origin check (there is no ambient cookie).

## Action per route

| Route | Requires |
| --- | --- |
| `POST /api/tasks` | `criar` (create) in the scope (project or server). An agent without `criar` still proposes: status forced to `proposta`, 201 with `note` |
| `PATCH /api/tasks/{id}` | status `feita`/`descartada`: `concluir` (complete); any other field or status: `editar` (edit). An agent does not take a proposal out of `proposta` (it can only discard it, with `concluir`) |
| `POST /api/tasks/{id}/approve` | `editar` on the task scope |
| `POST /api/tasks/{id}/dispatch` | `hil` or an agent with `editar` on the task scope (its job is born `approved`); closed body `{agent, tier}`; creates a `run_agent` job `requested` (Hil's approval), or `approved` if the agent has a current run permission (`approved_by = "permissão:<agente>"`) |
| `PUT` and `DELETE /api/agents/{agent}/run-grant` | only the human `hil` with an own session of the `local` provider (not stub, not a loaned session); agent and other user 403, no session 401 |
| `POST/PATCH/DELETE /api/routines*`, `POST /api/routines/{id}/pause|resume`, `PUT/DELETE /api/gate-rules*`, `PUT /api/routines/settings` | `hil` with an own `local` session, or an agent token with the `editar` action on the server |
| `POST /api/knowledge/changes`, `POST /api/knowledge/changes/{id}/approve|reject`, `GET /api/knowledge/changes/{id}/content` | same rule as `run-grant`: only `hil` with an own `local` session (docs management) |
| `POST /api/knowledge/validate` | any authenticated principal (writes nothing) |
| `POST /api/alerts/{id}/ack|dismiss|task`, `POST/PATCH /api/alert-channels*`, `POST /api/alert-channels/{id}/test`, `POST/PATCH/DELETE /api/notify-rules*`, `PUT /api/alerts/settings` | same rule as `run-grant`: only `hil` with an own `local` session, **including "Ciente" (Acknowledge), "Chamar agente" (Call agent) and dismiss** (see Alerts) |
| `/api/agents*` and `/api/grants*` (POST, PATCH, DELETE) | only the human `hil` |
| `POST /api/jobs/{id}/approve` and `/reject` | `hil`; an agent with `editar` on the scope, only for `run_agent` |
| `PUT /api/settings/today_layout` | only the human `hil` |
| `POST /api/projects/{slug}/changes` and `/changes/summaries` | `editar` on the project |
| `POST` and `PATCH /api/projects/{slug}/docs` | `editar` on the project |
| `PATCH /api/projects/{slug}` | `editar` on the project |
| `POST /api/events` and `/api/events/{id}/resolve` | `editar` in the `servidor` (server) scope |
| `POST /api/sync` | any authenticated principal |
| `POST /api/jobs` | producer token (file) **or** agent token with `criar` on `servidor` |
| `POST /api/jobs/from-template` | `criar` on `servidor` (human `hil` or an agent with the grant); the job still requires approval |
| `POST /api/projects/{slug}/secrets/{id}/reveal` | only the human `hil` with a session of the `local` provider (not stub, not a loaned session); `prod` always 403 |
| `POST /api/auth/login`, `/logout` | no principal; Origin check |
| `GET /api/auth/me` | current principal or 401 |

Scopes: a `projetos` (projects) grant with a project applies only to it; with an empty project it applies to all; `servidor` is separate (not inherited from "all projects"). Human users are registered only through the CLI: there is no HTTP route to create a user or change a password.

## Default grants (will change)

`POST /api/agents` accepts `default_grants`: `"all"` (**current default, Hil's decision**: an all-projects grant and a server grant, both with criar, concluir and editar) or `"none"` (no grants; the agent only proposes). **The default will change to `"none"`** when Hil decides; the enforcement is already real and tested with limited grants.

## User CLI

`python -m server.auth.cli set-password <user> | list-users | disable <user> | enable <user> | revoke-sessions <user>`. The password comes from `getpass` (twice, minimum 12 characters), is never printed or logged; changing the password revokes the sessions. Run as the database owner (`zcockpit`).

**Session loaned to an agent:** `sudo -u zcockpit env COCKPIT_DB=/opt/data/z-cockpit/cockpit.db /opt/z-cockpit/venv/bin/python -m server.auth.cli grant-session hil` asks for the password once in Hil's terminal, checks it and writes a session token valid for 3 minutes (`--minutes`, maximum 10) to `/opt/data/z-cockpit/.loan-session` (0640, group `zcockpit`). It does not renew (the absolute cap falls at the end of the loan) and neither the password nor the token is printed. The agent uses it as the `zc_session` cookie and deletes the file at the end. The session belongs to `hil`, so it carries the same permissions as theirs.

`--hold` (shortcut: `mcmds cockpit-acesso [minutos]` or the `melchior-commands` menu, default 30, maximum 60) stays in the foreground: Ctrl+C, SIGTERM or closing the terminal revokes the session and deletes the file. If the process is forcibly killed, the expiry time applies.

## Authentication pending items

- Nginx: today it removes `Cookie` and `Authorization` on `/cockpit/api/`; it needs to pass them through (and `Origin`, `Host`, `X-Real-IP $remote_addr`, `X-Forwarded-Host`) for `local` and the tokens to work.
- Publish `web/login/` at `/cockpit/login/` and make the shell point to it (the shell belongs to another agent).
- External providers (OIDC, passkeys) and MFA.
- Reads remain open (`COCKPIT_AUTH_READS=open`) while the shell reads without login; switch to `required` once it knows how to sign in.
- The per-IP write rate limit (60/min) planned in the section below still exists only in nginx.
- The per-user login limit lets an attacker lock Hil out for 15 min by typing wrong passwords (trade-off accepted for security); the attacker's IP is also blocked.
