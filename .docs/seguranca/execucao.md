---
id: cockpit.seguranca.execucao
title: "Security: approval, execution and jobs"
summary: "Separation of UI, approver and runner; per-agent run permission; producer token; jobs and runner; the docs_write executor of docs management. Read when touching jobs, approval or dispatch."
kind: reference
tags: [seguranca, jobs, runner, aprovacao]
parent: cockpit.seguranca
status: stable
updated: 2026-12-28
---

# Security: approval, execution and jobs

## Context

No HTTP handler executes a command: execution belongs to the runner, from approved jobs. Status: implemented (tasks 03 and 40). Approval, per-agent advance permission, the producer token and the runner are covered here. Routines that create jobs are in [rotinas-alertas.md](rotinas-alertas.md).

## Approval and execution

Strict separation:

| Who | May |
| --- | --- |
| UI (browser) | list `jobs`, create a job **only from a fixed server template, a fixed report action or by dispatching an existing task** (task id + agent + tier, closed lists; prompt and folder built by the server; for an action, only the action id and the server revalidates target/commit/allowlist), approve, reject (only `melchior`), edit project fields |
| Producer (agent/script) | create `jobs` with a token, ingest deploys and executions |
| Runner | execute `jobs` in `state=approved` |
| Collector timer | execute `collect_requests` written by `/api/sync` and `/api/databases/{id}/check` |

Rules:

1. **No HTTP handler executes a command.** Job execution only in `runner.py`; on-demand collection only in the collector timer. The handler only records the request.
2. Closed `kind`: `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (the latter only through docs management: [Docs management](#docs-management-docs_write)).
3. `payload` is validated by schema at creation and is **immutable** afterwards. The UI sends neither command nor content: it picks the id of a fixed template defined on the server (or of a fixed report action: `publish_front`, `install_cockpit`, `restart_cockpit`), and `kind`, project and `payload` come from the template/action revalidated on the server. Every job created this way goes through approval.
4. `timeout` mandatory per `kind` (e.g. agent 900s, deploy 300s, backup 3600s).
5. Log in `/opt/data/z-cockpit/logs/{job_id}.log`, `0600`.
6. A job without approval expires in 24h.
7. `restart_service` and `deploy` require double confirmation in the UI (two clicks, not one).
8. Every execution generates an `event` with target, result and how to roll back.

### Per-agent run permission (task 40)

Approval of a dispatch job is **human** (`hil`, `POST /api/jobs/{id}/approve`) or **given in advance** by a
current permission of the agent (table `agent_run_grants`, set only by `hil` and revocable). Rules:

- Default: an agent without permission (or with `auto_run: false`) **does not run on its own**.
- Every limit is optional (`null` = no limit): `tiers`, `repos`, `daily_limit`, `expires_at`. Full freedom only
  if Hil grants it. A sensitive task (security, deploy, vault, secrets; word list in
  `server/run_grants.py`) is excluded by default; `allow_sensitive: true` releases it.
- Even with full freedom: prompt and `cwd` are still built by the server; the folder must be inside
  `COCKPIT_REPOS_BASE` at creation and is revalidated by the runner; the vault is not opened by a job.
- Writing the permission: only `hil` with an own `local` session (same rule as the secret reveal). An agent with
  a loaned session does not grant itself execution.
- Evaluation, daily count (UTC, per agent: swapping the permission does not reset it) and INSERT in the same
  `BEGIN IMMEDIATE` transaction.
- Revoking (or swapping) takes effect immediately: pre-approved jobs still `approved` become `rejected`; the
  permission is reread on every creation. Revoking the agent revokes the run permission.
- Audit: `approved_by = "permissão:<agente>"`; an event with a summary of the permission used (id, limits, usage of the day);
  an event on setting and on revoking; the history of permissions stays in the table.

## Producer token

- File `/opt/data/z-cockpit/producer.token`, owner `zcockpit`. How the producers (scripts and agents running as `melchior`) read the token is an implementation pending item.
- Read only by the server; never exposed in a response, log or SPA.
- Manual rotation: generate a new one and update whoever consumes it. The file is read on every request, with no restart.
- Fails closed: a missing or empty file, with fewer than 16 characters or with a non-printable character gives 503. A trailing newline is ignored.
- Generation: `install -m 600 -o zcockpit` and `openssl rand -hex 32` on the host, never printed (see `deploy/README.md`).
- Constant-time comparison (`hmac.compare_digest`).

## Jobs and runner (implemented in task 03)

- `payload` validated by kind with `extra="forbid"` and strict types; `target` is a **name** that the server resolves in the allowlist
  (`COCKPIT_JOB_TARGETS_FILE`: absolute script or `*.service`); the runner revalidates at execution time. A SQLite trigger
  prevents editing `payload_json`/`kind` and reopening a job in a final state.
- Runner: `shell=False`, argument list, minimal environment (PATH, LANG; HOME only for `run_agent`), timeout per kind
  (agent 900s, deploy 300s, restart 60s, backup 3600s), process group killed on timeout, output kept up to 1 MB.
  The prompt goes as a single argument.
- Job log in `COCKPIT_JOB_LOG_DIR/{id}.log`, `0600`, opened with `O_NOFOLLOW`, passed through `redact`; `jobs.error`,
  `agent_runs.error` and `events` too. The prompt never goes to the log or to events.
- Each job runs once: `approved → running` is an atomic claim (`BEGIN IMMEDIATE`). A job `running` for more than 2h becomes
  `failed` (runner interrupted) and is not re-executed.
- Double confirmation: single-use token (5 min), only the sha256 in the database. **It is not a defense against a client with API access**
  (whoever can approve also receives the token); it protects against an accidental click. The real defense is the pending authentication.
- Pending items for Hil: authentication of the approver (today `X-Actor` is not proof); `restart_service` permission for
  `zcockpit` (polkit); credentials and writing of `agent-fallback.sh` for `zcockpit`; how producers read the token.
- `run_agent` only sets a working directory when the payload carries `cwd_project` (dispatch of a project task,
  `POST /api/tasks/{id}/dispatch`). `cwd` rule: the runner, **at execution time** (not only at creation), computes
  `realpath(COCKPIT_REPOS_BASE/<slug>)` and refuses (job `failed`, redacted error, nothing runs, no `agent_runs`) if the slug
  does not match the slug regex or contains `..`, if the folder does not exist or is not a directory, or if the real path does not
  start with `realpath(base) + "/"` (symlink pointing outside, the base itself). The resolved path goes to `run_limited(cwd=)`.
  Without `cwd_project`, the project only links the record. `agent_runs.task` receives the ref of the dispatched task. The "after" quota
  is that of the requested agent, even if `agent-fallback.sh` switches agents.
- Dispatch: the body accepts `agent`, `tier`, `not_before` and `instruction` (up to 800 characters; an agent's one is signed with its name). The prompt is a fixed server text
  with ref, redacted title (up to 200), slug and folder, and **after the rules** the task text, the report of the previous execution and the
  `instruction`, redacted and between markers (`<<<TAREFA`, `<<<REPETICAO`) as **data**: the text warns that nothing there revokes the rules, and
  `TAREFA>>>`/`REPETICAO>>>` inside the text are neutralized. Decision of 2026-12-11: before, the body was not included (the agent read it through the API),
  but agents in a sandbox without network could not reach the API and worked without the request. The accepted risk is injection by whoever can edit the body
  of a task; that is why the prompt comes after the rules, the text is redacted and the whole prompt is limited to 24,000 characters, and the agent remains under the
  project's `AGENTS.md`, the job approval and the run permission. Tests in `tests/red/test_dispatch_attack.py`.

- Agent concurrency (2026-12-12): the agent runner has 5 slots (`z-cockpit-agent-runner@1..5`) and `max_agent_jobs` (default 5) gives the
  global limit. The `claim` only holds back an approved `run_agent` job if the **same agent** is already running another one (one task at a time per agent) or if the
  **same project** already has an agent running (one at a time per project; server tasks, without a project, count as a single project). Different
  agents on different projects run together. A blocked job does not hold back the ones behind it. Each stopped job gets a `wait_reason` (see [jobs](../api/jobs.md)).

## Docs management (`docs_write`)

Fifth job type (2026-12-06), with its own rules. Design in [gestao.md](../conhecimento/gestao.md).

- It is **born only** from `POST /api/knowledge/changes` (the `hil` with an own local session; agent, other human, stub and loaned session: 403) and is **only approved** in `POST /api/knowledge/changes/{id}/approve` (same rule). Producer (`POST /api/jobs`), fixed template, routine, dispatch and run permission do not accept `docs_write` (`validate_payload` refuses); `POST /api/jobs/{id}/approve|reject` gives 409.
- It is born `requested`; immutable payload `{change_id, plan_sha256}`; the content is kept in `knowledge_changes` (plan and target immutable by trigger; content can only be erased, and is erased in the final state). Public reads never return content.
- The generic runner never picks up `docs_write` (not even without `--kinds`; `--kinds docs_write` exits with 2). What executes it is `python -m server.docs_writer --once`, in the unit `z-cockpit-docs-writer`: `zcockpit`, `UMask=0002`, no network, no capabilities, write access only to the database and to `.docs` and `.git` of the repositories in the list (`hooks`, `config` and `info` of `.git` remain read only). The list lives in two places, changed only by Hil: `COCKPIT_DOCS_WRITE_REPOS` and the unit's `ReadWritePaths`.
- The executor revalidates everything at write time (job and plan, repository, clean `.docs/`, path, symlink, hash, zk), writes through a folder descriptor, commits with low-level commands with hooks, filters and fsmonitor disabled, never pushes and undoes everything on any failure. Error, log and events (`knowledge.change.*`) redacted and without content.
- It fails closed if the repository owner would not have write access to what the executor creates (group of the new files).
