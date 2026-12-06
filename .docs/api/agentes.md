---
id: cockpit.api.agentes
title: "API: agent context, agents, grants and runs"
summary: "Context the agent consults before editing, agent and token registration, write grants, runs and overview. Read when dealing with agent permissions."
kind: reference
tags: [api, agentes, concessoes, tokens, contexto]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: agent context, agents, grants and runs

> **TL;DR:** Routes: `GET /api/agent/context`, `/api/agents` (GET, POST, PATCH, token, DELETE), `/api/grants` (GET, POST, PATCH, DELETE), `GET /api/agents/runs`, `GET /api/agents/overview`.

## Context

What the agent consults before editing (`/api/agent/context`), how agents and grants are managed and how to see recent runs. Part of the API reference: index in [api.md](../api.md).

## Agent context

### `GET /api/agent/context?project=<slug>`

The call the agent makes before editing a project. Accepts `Authorization: Bearer zc_...` (shows that agent's permissions) or the human session.

| Field | Content |
| --- | --- |
| `project` | slug, name, category, stage, active, on ice, next action, review, signal |
| `access` | local path, remote (without credentials), reference branch, whether it is git |
| `tasks` | open tasks of the project and the server (`proposta`, `aberta`, `em_andamento`), each with `assigned_to` |
| `assigned_to_me` | only with an agent token: open tasks assigned to the token's slug, for the requested project and the server. Without a token the key does not exist |
| `decisions` | project decisions (ADR) |
| `docs` | current versions of PRD and specification, without the body |
| `memory` | last summary, 10 recent records, `full_count`, `needs_summary` |
| `server_health` | real summary of the collectors: `state` (`ok`, `degraded` or `unknown`), `collectors` (state and age), `problems`, `never_ran`, worst `quota`, last `backup`, nearest `cert`, `docker` and `notifications` |
| `permissions` | the author's actions (`criar`, `concluir`, `editar`) on the project and the server, from the grants of the authenticated principal; `enforced: true` (write routes apply the same rules). Without a credential, everything `false` and `actor: null` |
| `rules` | the rules for working with the cockpit |

Permissions: `hil` has all of them. A registered agent has the actions of its active grants (per project, for all projects, or server). An unknown author has none. Write routes do not apply these permissions yet.

## Agents and grants

Every permission is Hil's first. Agents receive and lose grants. Revoking never deletes: it writes `revoked_at`, and the history stays.

### `GET /api/agents?include_revoked=false` · `GET /api/agents/{slug}`

Agents with their active grants. Never returns a token or hash.

### `POST /api/agents` (write)

Only the human `hil`. Body: `{ "slug": "codex", "name": "Codex CLI", "ssh_key_ref": "id_ed25519_codex_zserver01", "default_grants": "all" }`. `default_grants`: `"all"` (default, decision by Hil: all-projects and server grant with criar, concluir and editar) or `"none"`; **the default will change**. The `slug` is the agent's author; `hil` is reserved. Response **201** with the agent and the **token, shown only in this response** (starts with `zc_`). The database stores only the sha256. **409** if the slug exists.

### `PATCH /api/agents/{slug}` · `POST /api/agents/{slug}/token` · `DELETE /api/agents/{slug}` (write)

Changes name or key; rotates the token (the previous one stops being valid and the new one appears only in the response); revokes the agent and all its grants.

### `GET /api/grants?agent=&project=&include_revoked=false`

Grants, with agent, scope, project, actions, who granted and when.

### `POST /api/grants` (write)

```json
{ "agent": "codex", "scope": "projetos", "project": "z-cockpit", "actions": ["concluir", "editar"] }
```

- `scope`: `projetos` (with `project`, or without it for all projects) or `servidor` (without `project`).
- `actions`: subset of `criar`, `concluir`, `editar`. Without `criar`, the agent can only propose tasks.
- **409** if there is already an active grant for the same agent, scope and project (use `PATCH`).

### `PATCH /api/grants/{id}` · `DELETE /api/grants/{id}` (write)

Replaces the actions (`{ "actions": [...] }`) or revokes the grant.

Permissions appear in `GET /api/agent/context`. Write routes do not apply them yet (decision by Hil: lock later).

## Agents: runs and overview

These routes are registered **before** `/api/agents/{slug}`, so `runs` and `overview` do not become slugs
(and these slugs are reserved in agent registration).

### `GET /api/agents/runs?agent=&status=&limit=`

`agent_runs` most recent first (`limit` 1..200, default 50). `quota_before`/`quota_after` = tokens used by the agent
in `agent-control.sh status` (longest window available), NULL if the script is missing or comes back malformed.

### `GET /api/agents/overview`

`recent_runs` (10), `failures_24h`, `queue` (`requested`, `approved`, `running`), `quota` (last row per provider and window,
with `reset_at` when the measurement brought the reset date) and `"9router": "não monitorado"` ("not monitored").

Grok: `reset_at` of the `grok:plan` / `monthly` row is the `resets_at` of the snapshot. The agent card shows "Ciclo mensal reinicia em" ("Monthly cycle resets on") with that date.

Codex: the screen reads `codex_plan.windows[]`. `codex_windows` remains in the API as the account's own windows (5 h and weekly). `codex_paid` says whether the
plan is paid: there is a 5 h or weekly window that had not yet renewed at the last measurement (valid for up to 7 days, even if old, so that a transient
collector failure does not change the decision). **A single rule** (`codex_quota.codex_local_applies`): a paid account uses the account's windows; without
them the local monthly cap applies (`codex:tokens`, `codex:requests`), which is the free plan's limit. With a paid account the quota collector does not
write the `codex:*` rows from agent-control, and every reader (`overview.quota`, Infra, alerts and the worst quota) ignores the ones already written. The
local rate windows (1 min and 30 min) remain.

`codex_plan` brings each official window with `state` (`ok`, `failed`, `stale`, `missing`) and the last measurement preserved; the
`codex:plan` rows of `quota` carry `state` and `available`. See [quota storage](../codex-quotas/armazenamento.md).

## Skills (Agentes · Skills: Agents · Skills)

Source: the `z-skills` repository (skills and flows from `fluxos/`, grouped by theme in `skills_core.THEMES`). `GET /api/skills` (the collection, who has each installed, and ours outside it), `GET /api/skills/item?id=`, `POST /api/skills/requests` (only hil: `save`, `create`, `install`, `import`) and `GET /api/skills/requests/{id}`. The API only writes the request to `/opt/data/z-cockpit/skills/inbox`; the one that applies, commits, pushes and takes inventory is `z-cockpit-skills.service` (`melchior` user, `server/skills_sync.py`). Containers (MALICE, CUBU) are read-only.

## GitHub sync (Portfólio: Portfolio)

`GET /api/git`, `POST /api/git/sync {repo?, check?}` (only hil) and `GET /api/git/sync/{id}`. What runs git is `z-cockpit-git.service` (`melchior` user, `server/git_sync.py`): it commits what is loose, pulls with rebase and pushes the current branch (never switches branches or forces). On conflict it undoes the rebase, pushes `sync/<host>-<sha>` and opens the PR (`gh`; without a login, it shows the link). Merge the PR with **merge**, not squash. It rejects a secret, a file over 50 MB, another owner's repository and a project with a running agent.
