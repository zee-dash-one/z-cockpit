---
id: cockpit.api.jobs
title: "API: jobs and approvals"
summary: "Job creation (producer and fixed templates), fixed actions from the report, reading, approval and rejection by `hil`. Read when creating or approving a job."
kind: reference
tags: [api, jobs, aprovacao, runner]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: jobs and approvals

> **TL;DR:** Routes: `POST /api/jobs` (producer), `GET /api/job-templates`, `POST /api/jobs/from-template`, `GET /api/jobs`, `GET /api/jobs/{id}`, `POST /api/jobs/{id}/actions/{action_id}`, `approve`, `reject`.

## Context

No route runs a command: the runner executes only `approved` jobs. `hil` approves and rejects any job; an agent with `editar` on the scope decides only `run_agent` jobs. Part of the API reference: index in [api.md](../api.md).

## Jobs and approvals (task 03; live after deploy)

Every `run_agent` job brings `task_ref` (`projeto#código` (project#code), read from the payload's `task_id`) and `task_url` (opens the task on the screen). The screen and the runner use this field; the summary ("Tarefa x#y → agente", Task x#y → agent) is only the fallback for old jobs. The PRD list (`prds`) also brings the `url` of each document.

No route runs a command. The runner (`python -m server.runner --once`, 1 min timer) executes only `approved` jobs,
respecting the global concurrency of routines (default: 1 `run_agent` and 2 scripts `running` at the same time, and never
two jobs of the same agent; the rest wait in `approved`). A job created by a routine stores the trigger in `jobs.routine_run_id`.
Closed `kind`: `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (the latter is only born and only decided through doc management, [conhecimento.md](conhecimento.md#doc-management-phase-2); here `POST /api/jobs` with it gives 422 and approve/reject give 409; the generic runner does not execute it). States: `requested → approved → running → done|failed`,
plus `rejected` and `expired` (requested more than 24h ago; applied on read and in the runner).

### `POST /api/jobs` (producer)

`Authorization: Bearer <token de produtor>` (producer token; file `COCKPIT_PRODUCER_TOKEN_FILE`). Body
`{"kind", "payload", "summary"?}`, extra fields forbidden everywhere. Payload per kind:
`run_agent` = `{agent: claude|codex|gemini|opencode|agy, tier: light|heavy, prompt (1..24000, sem NUL), project?, task_id?, cwd_project?}` (sem NUL = without NUL)
(`task_id` must exist; `cwd_project` must be equal to `project`; both only appear in the payload when sent);
`deploy|restart_service|backup` = `{target}` with the target in the server allowlist (`COCKPIT_JOB_TARGETS_FILE`).
In `deploy`, `commit` (lowercase hex sha of 7 to 40) is optional and is only accepted when the target, in object form, declares
`"revision": true`; the script receives the commit as its last argument. An old target (only the script path) keeps accepting
only `{target}`.
Responses: 201 with the job; 401 token absent/wrong; 503 token not configured (fails closed); 422 invalid kind/payload/project
(the response never echoes the payload); 413 body above 2 MB; 429 queue with 200 `requested` jobs.
`requested_by` becomes `producer` or `producer:<X-Actor>` (producer token), or `agent:<slug>` when the token is from an agent with `criar` on `servidor` (without the grant: 403).

### `GET /api/job-templates` · `POST /api/jobs/from-template`

Fixed server templates (`server/job_templates.py`), with `available` (target in the allowlist) and `needs_double_confirm`.
`from-template` accepts **only** `{"template_id": "..."}`: any other field or format gives **400**; unknown
template 404; template without a target in the allowlist 422. The created job is left `requested`.

### `GET /api/jobs?state=&limit=` · `GET /api/jobs/{id}`

`state` outside the list gives 422. The read expires overdue jobs before responding. Never returns `confirm_hash`.

`previous_summarized`: `true` when the prompt took the previous report summarized to fit. `wait_reason`: in `run_agent` jobs in `requested` or `approved`, the written reason why they are not yet running (waiting for approval,
scheduled, the same agent is already on another task, the same project already has an agent working, no slot because of the global limit, or "nada a segura: entra
no próximo disparo", meaning nothing is holding it: it starts on the next trigger). It is the same rule as the runner's `claim` (`runner.wait_reason`); the screen shows it in the bell, in the queue and in the run notice.
In other jobs it is `null`.

### `POST /api/jobs/{id}/approve` · `POST /api/jobs/{id}/reject` (write)

The authenticated human `hil` (session) decides any job. An agent with `editar` on the scope decides only `run_agent`; `deploy`, `restart_service`, `backup` and `script` stay with `hil`. Another user or a producer token give 403/401. Atomic transition:
deciding again, approving a rejected or expired one gives **409**. `deploy` and `restart_service`: the 1st approve returns
**428** with `confirm_token` (single use, 5 min, stored only as sha256); the 2nd approve sends
`{"confirm_token": "..."}`. A wrong token, one from another job, used or expired gives 403; asking again generates another and invalidates the previous one.

### `POST /api/jobs/{id}/actions/{action_id}` (write)

Fixed actions proposed in the report of a `run_agent` execution (`server/delivery_actions.py`), derived by the server
from the commits since `started_at` and the files they touched, **never** from the report text: `publish_front`
(`deploy` on target `z-cockpit-front`, changes `web/`), `install_cockpit` (`deploy` on target `z-cockpit`, changes the backend and the
installed copy differs) and `restart_cockpit` (`restart_service` on target `z-cockpit`, changes the backend and the installed copy
already matches). `report.actions` brings `id`, `label`, `kind`, `target`, `commit`/`commit_short`, `effect`, `steps`,
`available`, `reason` and `job_id`; the read (`GET /api/jobs/{id}` and `GET /api/tasks/{id}/reports`) re-evaluates
`available`/`reason` against the current allowlist and adds `job_state`, `job_error`, `job_ended_at` and `job_exit_code` of
the action's job.

The POST receives only the action id in the path (the client does not choose command, target or commit) and is exclusive to the human
`hil` with a session: 401/403 otherwise. It revalidates the fixed definition, the allowlist and the commit, creates the job `requested` with
`requested_by=hil`; approving follows the normal flow (`/approve`, double confirmation for `deploy`/`restart_service`). 201
with the job; 404 nonexistent job/action; 422 target outside the allowlist, target without `revision: true` or invalid commit; 409 if
the action already points to a `requested`/`approved`/`running`/`done` job (duplicate); 429 queue full. After a failure
(`failed`/`rejected`/`expired`), the same action can be requested again.
