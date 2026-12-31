---
id: cockpit.api.permissao-execucao
title: "API: per-agent execution permission"
summary: "Agent execution permission (run-grant): tiers, repositories, daily limit, expiry, revocation and the evaluation when a dispatch job is created. Read when changing automatic approval."
kind: reference
tags: [api, agentes, permissoes, jobs, despacho]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: per-agent execution permission

> **TL;DR:** Routes: `GET`, `PUT` and `DELETE /api/agents/{agent}/run-grant`. The evaluation happens in the same transaction as the job INSERT.

## Context

The permission that pre-approves an agent's jobs, set only by `hil` with a local session, and how the server evaluates it. Part of the API reference: index in [api.md](../api.md).

## Per-agent execution permission (task 40)

Table `agent_run_grants` (separate from `agent_grants`, which is the task write grant). One active
permission per agent in the execution list (`claude`, `codex`, `gemini`, `opencode`, `agy`); another slug gives **404**.
Default for an agent without permission: **does not run on its own** (every job waits for Hil).

**Dispatch by an agent (since 2026-12-31):** an agent with `editar` on the task dispatches without this permission. When the permission does not
cover the request (tier, repository, daily limit, sensitive task), the job is still born `approved`, in the name of the agent that dispatched it.
The permission keeps deciding what the `despachar-tarefas` routine runs on its own. An agent with `editar` can also approve a `run_agent` job
that a routine left waiting. To be revisited in the security review.

### `GET /api/agents/{agent}/run-grant?history=true`

`{"agent", "grant": {...} | null, "default", "used_today", "history": [...]}`. `grant` brings `id`, `auto_run`,
`tiers`, `repos`, `daily_limit`, `expires_at`, `allow_sensitive`, `granted_by`, `granted_at`, `revoked_at`,
`revoked_by`. `used_today` = the agent's pre-approved jobs since 00:00 UTC. Reading follows `COCKPIT_AUTH_READS`.

### `PUT /api/agents/{agent}/run-grant` (write, only the human `hil` with an own `local` session)

```json
{ "auto_run": true, "tiers": ["light"], "repos": ["z-cockpit"], "daily_limit": 5,
  "expires_at": "2026-12-31T23:59:00Z", "allow_sensitive": false }
```

- All fields are **required and explicit**, except `allow_sensitive` (default `false`). `null` = no limit:
  `tiers` null = any tier; `repos` null = any project under `COCKPIT_REPOS_BASE` (and server tasks);
  `daily_limit` null = no daily limit; `expires_at` null = until revoked. Full freedom = everything `null`.
- An empty list is not valid (use `null`); `daily_limit` ≥ 1 (to block, `auto_run: false`); `expires_at` ISO 8601
  **with time zone** and in the future (stored in UTC); `repos` must be a valid slug of an existing project.
- Replacing = revokes the active permission (rejecting pre-approved jobs not yet started) and writes another; the
  history stays. Generates an event with the permission summary.
- Errors: **401** without a session; **403** agent token, another user, `stub` mode or borrowed session
  (`grant-session`); **404** agent outside the list; **413** body above 16 KB; **422** extra field, missing
  field, wrong type or invalid JSON, with `detail = [{"field", "message"}]` in Portuguese.

### `DELETE /api/agents/{agent}/run-grant` (write, same rules)

Revokes with immediate effect: the jobs `approved` by this permission that have not yet started become `rejected`
(the response brings `jobs_rejected`). Without a permission in force: **404**. `DELETE /api/agents/{slug}` (revoke the agent)
also revokes the execution permission.

### Evaluation (when the dispatch job is created)

In the same `BEGIN IMMEDIATE` transaction as the INSERT (the daily limit is not exceeded with simultaneous requests). The job is born
`approved` only if **everything** holds: active permission with `auto_run`, not expired; agent not revoked in `agents`;
tier in the list (or `null`); project in the list (or `null`; a server task only with `repos` null); the folder
`<base>/<slug>` exists and stays inside the base; non-sensitive task (title, body or slug containing segurança, security,
deploy, cofre, vault, segredo, secret, senha, password, token, credencial), unless `allow_sensitive`; today's usage
below `daily_limit`. Any failure: `requested`, waiting for Hil. The runner revalidates the `cwd` when executing.
