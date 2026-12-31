---
id: cockpit.web.fluxo-projeto
title: "Web app: project flow (create, run, approve)"
summary: "Project from Portfolio: new project, sequence 01-03, folder prepared by the runner, Run with OpenCode and Approve. Read when touching api_projects, scaffold or runner."
kind: reference
tags: [web, app, projetos, opencode, tarefas]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: project flow (create, run, approve)

## Context

Everything through the `#/portfolio` screen, without a shell. Security deliberately simple in this phase (decision by Hil on
2026-12-07: first confirm concept and use; harden later). Security pending items at the end.

## Step by step for Hil

1. **Novo projeto** (New project; button at the top of **Portfólio** (Portfolio)): name (the new folder comes from it) or an existing unregistered folder;
   type; **Já deixar ativo** (Make active right away) and, with 3 active, which one leaves. `POST /api/projects` (only `hil`).
2. **Ativar** (Activate) a project from the parking lot: button on the row. With 3 active, a choice of which one leaves (two `PATCH`).
   Deactivating always sends it back to the parking lot.
3. **Próximo passo** (Next step; panel on the project page): shows the current task (open and with dependencies done: first the one that is running or whose
   last run failed, otherwise the one with the lowest code),
   the state of the folder and that of the last run. **Executar com OpenCode** (Run with OpenCode) creates the job; **Aprovar execução** (Approve run) appears right
   there. The runner picks it up within 1 minute.
4. Task proposals made by an agent without permission to create appear in the same panel, with **Aprovar** (Approve) and **Descartar** (Discard).

## Changing a document

In the **Conhecimento** (Knowledge) reader (`#/conhecimento/<id>?projeto=<slug>`), two paths, both only with the `hil` session:

- **Editar** (Edit): you yourself, through doc management. Applies to any registered project (`COCKPIT_DOCS_WRITE_REPOS=*`,
  since 2026-12-08).
- **Pedir a um agente** (Ask an agent): opens the module below, already with the document and section in the context.

## Ask an agent (module)

Window in the bottom right corner, without blocking the screen, opened by the Knowledge reader and by the project's **Próximo passo**.
It carries the context of where it was called from (removable items), the agent and the request text. Three modes: **aprovar e executar
agora** (approve and run now; default), **só registrar a tarefa** (only record the task) or **agendar** (schedule; up to 90 days; scheduling already approves). Code: `lib/agent-ask.js`
(context and task, pure) and `lib/ask-panel.js` (window). A new place that calls it: a `*Context()` function and `askAgent()`.

Scheduling: `jobs.not_before` (`POST /api/tasks/{id}/dispatch` with `not_before` in UTC); the runner only picks it up from
that time on, and `POST /api/jobs/{id}/reject` cancels a scheduled one that has not started.

## MALICE as the executing agent

`docker exec malice-hermes ... hermes chat --oneshot`. The container does not see the files: the request carries the task text
and it works on the server over SSH, commits and runs `git push`. Success only with the last line `RESULTADO: OK`.
It runs only at Hil's request: outside routines, notification rules and automatic permission (`jobs_core.AGENTS`).

## Following a run

Every request (**Pedir a um agente**, **Próximo passo**, assignment, **Aprovar** in the **Fila** (Queue)) opens a card in the stack on the right edge
(`#watch`) that **does not disappear on its own** and updates every 3 s through `GET /api/jobs/{id}` and, when there is a task,
`GET /api/tasks/{id}`: sending → awaiting approval → queued → running → run finished with next
steps, task completed, or failure. Each card says what happened and the available action. It has **Fechar** (Close), **Ver tarefa** (View task)
(text, status and end of the error) and, depending on the state, **Aprovar execução**, **Verificar entrega e retomar** (Check delivery and resume; the click
already approves) or **Atualizar documento** (Update document). The whole stack collapses through the narrow button on the edge; the tab shows the count
and one click restores the cards. Collapsing does not close the tracking or trigger a new run; hidden cards leave the
keyboard order (`inert`) and receive no clicks. The collapsed state is kept in `localStorage` (`cockpit.jobs.stack`). The cards come back
after reloading the page (`cockpit.jobs.watch`). Code: `lib/job-progress.js`, `job-watch.js`, `job-toast.js`.

When the report brings `actions` (fixed actions derived by the server from the run's commits), the card, the report
dialog and the task dialog show each action with label, target, commit and effect; an unavailable one appears with the
reason and a disabled button. The single button creates the action job (`POST /api/jobs/{id}/actions/{action_id}`), answers the
double confirmation (428 + `confirm_token`) and follows the created job in a new card in the stack. An action with a job
`requested`/`approved`/`running`/`done` only shows the state and does not request again; a failure shows the error and lets you try
again. Code: `lib/delivery-actions-ui.js` and `lib/run-report-ui.js`.

In `#/agentes/fila`, the last failed run of each task has **Executar de novo** (Run again).

Limit: there is no live agent output (the log is only written at the end and is `0600`).

## Default sequence

Every new project is born with `01 Brainstorming` → `02 PRD` → `03 Plano de tarefas` (task plan) (`api_projects.SEQUENCE`).
03 creates the build tasks in the cockpit (codes from `10` on, with `depends_on`). If the folder already has
`.todo/`, 03 converts those files into tasks and archives the folder in `.todo/.done/`: the cockpit stays as the single list.

## What the runner does

- Before the first run of a **registered** project, `scaffold.ensure_project` creates what is missing: folder, `git init`,
  `AGENTS.md` (how to work and how to talk to the API), `.gitignore`, `.docs/INDEX.md` and `zk`. It never overwrites.
  An unregistered slug never gets a folder.
- OpenCode runs headless in the project folder, 15 minutes at most: `opencode run --auto --archived -m <modelo> "<pedido>"`.
  It uses the shared background service (no `--standalone`), a single fixed model (default `opencode/hy4-flash-free`,
  `COCKPIT_OPENCODE_MODELS` takes only the first entry — there is no fallback), and calls are serialized by a lock with
  a minimum interval (`COCKPIT_OPENCODE_INTERVAL`, 12 s default) anchored in `COCKPIT_OPENCODE_PACE_FILE` so the runner
  slots never fire a burst. A `429 provider.free-limit` from the free tier is retried with bounded backoff
  (`COCKPIT_OPENCODE_BACKOFF`, 20/40/60 s); other errors return immediately.
- Grok Build runs headless: `grok --always-approve --sandbox disabled -p "<pedido>"` (`COCKPIT_GROK`). The sandbox is
  disabled so that `grok usage` can write its state in `~/.grok`. The runner still has no `sudo`. Like MALICE,
  it only runs when Hil asks.
- On start, the task becomes `em_andamento`; on finishing without error, `feita` (the agent needs no permission for that).
  Failed or interrupted: the task goes back to `aberta`.

## Security pending items (for the next phase)

- Alert investigation through MALICE is waiting for a decision on its access scope.

- `--auto` approves every OpenCode tool inside the folder, including shell commands.
- The OpenCode token has permission to create tasks in any project (that is why the plan goes in as `aberta`, not as a proposal).
- Approval is still one by one by Hil; no automatic permission is turned on.
- The docs runner can write to the whole `/data/git/z-one` base (drop-in `todos-projetos.conf`).
