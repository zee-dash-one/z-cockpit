---
id: cockpit.api.tarefas
title: "API: tasks and dispatch"
summary: "Task CRUD (S-NN and project), proposal approval and dispatch to an agent with a tier. Read when creating, changing or dispatching a task through the API."
kind: reference
tags: [api, tarefas, despacho, agentes]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: tasks and dispatch

> **TL;DR:** Routes: `GET /api/tasks`, `GET /api/tasks/{id}`, `POST /api/tasks`, `PATCH /api/tasks/{id}`, `POST /api/tasks/{id}/approve`, `POST /api/tasks/{id}/dispatch`.

## Context

Server and project tasks, filters, creation, changes, approval and the dispatch that creates a `run_agent` job. Part of the API reference: index in [api.md](../api.md).

## Tasks

**Server** tasks (`scope=servidor`) are generic, without a project, with code `S-01`, `S-02`… **Project** tasks (`scope=projeto`) live inside a project, with code `01`, `02`… See [glossario.md](../glossario.md).

### `GET /api/tasks?scope=&project=&status=&assigned_to=`

Lists tasks. Optional filters. `assigned_to=<slug>` filters by assignee; `assigned_to=none` brings those without an assignee. Returns `{ "tasks": [ … ] }`.

### `GET /api/tasks/{id}`

One task, with the `body` (goal and checklist in markdown).

**Task format:**

| Field | Meaning |
| --- | --- |
| `id` | identifier |
| `scope` | `servidor` or `projeto` |
| `project` | project slug, or `null` in the server scope |
| `code` | code within the scope |
| `title`, `body` | title and text |
| `status` | `proposta`, `aberta`, `em_andamento`, `feita` or `descartada` |
| `priority` | `alta`, `media`, `baixa` or `null` |
| `depends_on` | list of codes of the same scope |
| `origin` | `api:<autor>` or `import:<arquivo>` |
| `proposed_by` | proposal author, when there is one |
| `assigned_to` | slug of the assigned agent, or `null` (no assignee) |
| `created_at`, `updated_at`, `completed_at` | dates (UTC) |

### `POST /api/tasks` (write)

Creates a task or a proposal.

```json
{ "scope": "projeto", "project": "z-cockpit", "title": "Validar a SPA no navegador", "status": "aberta" }
```

- `status`: `aberta` (default) or `proposta`. An actor with the task's edit grant can open a proposal.
- `code`: optional. If empty, it is generated (next number of the scope).
- `project`: required in the `projeto` scope, forbidden in the `servidor` scope.
- `assigned_to`: optional; agent slug (see `PATCH`). An agent can only assign if it has `editar` on the scope (otherwise **403**).
- Response: **201** with the task. **409** if the code already exists in the scope.

### `PATCH /api/tasks/{id}` (write)

Changes `title`, `body`, `status`, `priority`, `depends_on`, `assigned_to`, `routine` or `parent`. Unknown fields produce **422**; an empty body produces **400**.

- `assigned_to`: assignee slug; `""` or `null` clears it. The slug must be in `jobs_core.AGENTS` (`claude`, `codex`, `gemini`, `opencode`, `agy`) or belong to an active (not revoked) agent; otherwise **422** `agente desconhecido` (unknown agent). Changing `assigned_to` counts as `editar`: an agent without `editar` on the scope receives **403**, including to assign itself. Assigning executes nothing. Generates an `update` event with `detail.assigned_to = [antes, depois]` (before, after) and `message` ("atribuída a X" (assigned to X) or "sem responsável" (no assignee)).
- Agents use the task grant for status changes, including on proposals. `concluir` allows `feita` or `descartada`, and `editar` allows other statuses. Changing to `feita` writes `completed_at`. Reopening clears the field.
- `parent`: code of the parent in the same scope. Attaches an existing simple task, without subtasks, as a subtask. The current code and `depends_on` remain. The parent becomes `complexa` if it is still simple. Errors: **404** parent nonexistent in this scope; **422** child that is not simple, child with subtasks, parent that is already a subtask or recurring, or self-attachment; **409** parent `feita` or `descartada`, or child already a subtask of another. `kind` remains forbidden in PATCH.
- Each change generates an audit event (`create`, `propose`, `approve`, `update`, `complete`, `discard`).

### Task types: `kind`, `parent`, `routine`

Design in [cerebro-tipos-de-tarefa.md](../cerebro-tipos-de-tarefa.md). Every task read brings `kind` (`tarefa`, `complexa` or `recorrente`), `parent_id` and `routine_id`.

- `GET /api/tasks?kind=&parent=`: filters by type or by the subtasks of a complex task (`parent` = its code).
- `POST /api/tasks` accepts `kind` (default `tarefa`), `parent` (code of the complex one; creates the subtask `<mãe>.NN` (parent code), which depends on the previous one) and `routine` (name; only with `kind: "recorrente"`). Errors: 404 nonexistent parent or routine; 422 parent that is a subtask or recurring, or `parent` with a `kind` other than `tarefa`, or `routine` on a task that is not recurring; 409 parent already `feita` or `descartada`.
- `PATCH /api/tasks/{id}` accepts `routine` (only on recurring ones; empty detaches) and `parent` (attaches an existing simple task; code and `depends_on` stay). Changing the state of a subtask recalculates that of the parent.
- A complex task read: `progress` (`total`, `done`, `next`) and `subtasks`. A recurring one read: `routine` (`name`, `enabled`, `trigger`).
- Dispatch: a complex task gives 409 (dispatch the subtask); a subtask out of order gives 409.

### How to cite a task: `ref` and `url`

Every task (in the API and in the agent context) brings `ref` (`projeto#código`, or `servidor#código`; project#code) and `url` (opens the Tasks screen already on the task, and in the right tab). The `code` alone (`05`) exists in every project and the `id` is internal to the API: whoever talks to a person always cites the `ref` with the `url`. The dispatch prompts tell the agent to do this, also for documents (node id and `#/conhecimento/<id>` link). The link base comes from `COCKPIT_PUBLIC_URL`. The screen searches by `projeto#05`, `projeto/5`, `#05` or `5`, and sorts the **Código** (Code) column by number.

### `POST /api/tasks/{id}/approve` (write)

Turns a proposal into an `aberta` task. Requires `editar` on the task scope. Other statuses produce **409**.

### `POST /api/tasks/{id}/dispatch` (write)

`hil`, or an agent token with `editar` on the task's scope (Hil's decision, 2026-12-31). When an agent dispatches, the job is born
`approved` in its name. Two brakes: agents dispatch the same task at most 5 times in 24 h (`COCKPIT_AGENT_DISPATCH_DAILY`), and only
`hil` reopens a `feita` task.

**Task state on dispatch:** as soon as there is a job (waiting for approval, queued or running) the task becomes `em_andamento`, and the event
stores `status: [anterior, "em_andamento"]`. If the job is not going to run (rejected, cancelled, expired or permission revoked) and the task has no
other active job, it goes back to `aberta`. A second dispatch while a job of the same task is active gets **409**.

**State at the end of the run** (`runner`): the task becomes `feita` when the agent finished well **and** the structured report has no items in
NÃO FEITO (not done) or PRECISA DE VOCÊ (needs you). With something pending, it goes back to `aberta` (as on failure), for a new round. A report out of format does not
block, but the screen marks "atenção" (attention).

Dispatches the task to an agent: creates a `run_agent` job that **is born `requested`** and only runs after
`POST /api/jobs/{id}/approve`, **unless** the agent has an execution permission in force
(see [Per-agent execution permission](permissao-execucao.md#per-agent-execution-permission-task-40)): then the job is born `approved`,
with `approved_by = "permissão:<agente>"`. Body: `{"agent": "claude|codex|gemini|opencode|agy", "tier": "light|heavy"}` plus, optional,
`not_before` (scheduling) and `instruction` (up to 800 characters, see below); any other field (`prompt`, `cwd`, `project`…) or wrong type gives **422**.

- The server builds the prompt from a fixed text (`api_tasks.DISPATCH_PROMPT`) with the task ref, the title
  (redacted, without line breaks, up to 200), the slug and the folder `<COCKPIT_REPOS_BASE>/<slug>`. **The task text goes along**,
  redacted (without secrets) and between the markers `<<<TAREFA` … `TAREFA>>>`, after the rules and as data: the agent may run in a
  sandbox without network or access to the local API, and with only the pointer it would not read the request. The context API
  (`?project=<slug>`; a server task uses `z-cockpit` and runs without a folder) stays as a complement. Everything fits in 24,000 characters
  (`jobs_core.MAX_PROMPT`). When space is short, the previous report is summarized (see below) and the task text
  goes whole. Only a huge task is cut, marked `[texto cortado]` (text cut). If fewer than `BODY_RESERVE` characters of it would fit, **422**.
- **Repetition.** If the task has already had a run, the prompt also carries the report of the last one (FEITO (done), NÃO FEITO, PRECISA DE VOCÊ and the git) and, with `instruction`, Hil's new instruction, between `<<<REPETICAO` … `REPETICAO>>>`. `instruction` is redacted, without the markers
  (`TAREFA>>>`/`REPETICAO>>>` become `... >>>`) and is stored in the task's `update` event. With `instruction`, a `feita` task can also be dispatched:
  it goes back to `em_andamento` (and `completed_at` is cleared). `descartada` and `proposta` remain rejected.
- **Summary of the previous report.** The report goes whole when it fits. When it does not, the server summarizes it by rules, with no model call
  (`run_report.brief`): repeated items are joined with a count, links become their label, long items are shortened, and items are left out (with `(+N itens)`) starting with
  what was already done; what is missing and what needs Hil go last. The summary opens with a notice that names the job holding the full report. The
  task event `message` says it too, and the job carries `previous_summarized: true`, shown in the run notice on the screen.
- Recorded payload: `{agent, tier, prompt, project, task_id, cwd_project}` (`cwd_project = slug`; server task: without
  `cwd_project` and `project = null`). `summary` = `Tarefa <ref> → <agente>`, `requested_by` = `hil`.
- If the task has no assignee, `assigned_to` becomes the agent. Generates an `update` event with `message`, `job_id` and,
  when applicable, `assigned_to = [null, agente]`.
- Response 201: `{"task": {...}, "job": {...}, "approval": {"approved", "approved_by", "grant_id", "reason"}}`.
  `reason` says why the job waits for Hil (e.g. `sem permissão vigente` (no permission in force), `tier heavy fora da permissão` (tier heavy outside the permission),
  `limite diário atingido (3/3)` (daily limit reached)) or `dentro da permissão` (within the permission). The task event carries `approved_by`, `grant_id` and
  `auto_approval`.
- Errors: 403 agent without `editar` on the task, or another user; 404 nonexistent task; 409 `proposta` or `descartada` task, or `feita` without
  `instruction` (without an instruction only `aberta` and `em_andamento`), or code/slug outside the pattern; 422 invalid body; 429 approval queue full.

**Author:** it is the authenticated principal (agent token slug, or the session's human user). `X-Actor` only counts in `stub` mode (tests); in `local` it is ignored, and with an agent token a value different from its slug gives 403. Each route requires a grant action (see the table in [seguranca.md](../seguranca.md)).

**Grants:** they are not applied yet. When Hil defines the rules, the check goes in here.
