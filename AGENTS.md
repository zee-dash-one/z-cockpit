# Agent guidelines — z-cockpit

> **Before looking for anything in the docs: use `python3 zk find --q <terms>` (at the repository root), not `grep -r` or your tool's text search.** Three commands: `python3 zk find --q <terms>` → `python3 zk show <id> --toc` → `python3 zk show <id> --section <anchor>`. It costs about 1,500 characters; `grep -r` costs 7 to 12 thousand tokens. The docs are in English: search with English words. Details in the rule on documentation in levels below.

Hil's personal portfolio and operations cockpit, and shared brain of the agents: tasks, decisions, project memory and server health. Read this file before touching anything.

## Single rule

1. Do what Hil asks above all else.
2. Documentation, code and commits in English. The interface stays in Portuguese; so do doc file names, ids and tags, and the prompts in [`.docs/prompts-despacho.md`](.docs/prompts-despacho.md), because code and other repositories depend on them.
3. This project **documents and builds** the cockpit. It does not authorize changing the host, nginx or other projects without an explicit request.
4. **Test before code:** write the failing test (`tests/blue` for behavior, `tests/red` for abuse; `web/app/test` for the screen), see it fail and only then implement. Work on `main`, without a branch per task, unless explicitly asked. Commits by scope, with reason, change and validation.
5. Never print a password, token, key or `.env` content in a log, commit or reply. Network values stay in `.env` (template in [`.env.example`](.env.example)).
6. **A single source of truth for each data item**, above all the external ones (list of agents, limits of each agent, knowledge docs, PRDs, server health and status): read from the source, never copy the value into a list, constant or text of your own; without a source, the screen says "sem medição" (not measured) and does not invent a number. See [.docs/fonte-unica.md](.docs/fonte-unica.md).
7. In the text, separate what was **verified**, the **decision** and what is **pending**. An old document does not reopen a decision that has already been replaced.
8. **Search the knowledge with `zk`, not with `grep -r`.** 3-command recipe: `zk find --q <terms>` (finds the right node and section, ~1,500 characters) → `zk show <id> --toc` → `zk show <id> --section <anchor>`. `grep -r` in `.docs/` spends 7 to 12 thousand tokens per question; `zk`, less than 2 thousand. `zk` ships with the repository: `python3 zk ...` at the root works in any copy; where the `zk` shortcut is on the PATH, it is the same thing. Changed something in `zk/`? Run `deploy/zk-sync.py` (see [ferramentas.md](.docs/conhecimento/ferramentas.md)). Start with [`.docs/INDEX.md`](.docs/INDEX.md) and read [`.docs/conhecimento/consumo.md`](.docs/conhecimento/consumo.md) if it is your first time; never load the whole folder. When writing or converting, follow [`.docs/conhecimento/escrita.md`](.docs/conhecimento/escrita.md): keep the general idea, resolve it point by point, with examples, progressively. Before committing, run `zk validate` and `zk build` and commit `.docs/_index.json` along with the change. The same rule applies in z-vault and cubu_bot, each with its own root id.

## Graphify

When investigating errors, tracing flows or assessing impact, consult the local graph when available and confirm the results in the sources. To generate, update or query this repository's graph, follow [cockpit.conhecimento.graphify](.docs/conhecimento/graphify.md). Use the versioned corpus and the local extraction defined in the guide. To search and read the documentation, follow the `zk` rule above.

## Reading order

[`README.md`](README.md) → this file → [`.docs/INDEX.md`](.docs/INDEX.md) (map by levels; rule 7) → the document on the subject.

## Documentation

### Product and interface

| Document | Content |
| --- | --- |
| [.docs/visoes.md](.docs/visoes.md) | the five views, layout of Today, signal rules (RAG) and KPIs |
| [.docs/prd-design-system.md](.docs/prd-design-system.md) | design system PRD: tokens, typography, geometry, components, screens, content priority and pending decisions |
| [.docs/design.md](.docs/design.md) | visual shell as built: regions, navigation, colors and rules of this phase |
| [.docs/zui.md](.docs/zui.md) | zui: generic interface framework (CSS + JS) extracted from the design system; decisions, names, grid and work order |
| [.docs/zui-orbit.md](.docs/zui-orbit.md) | z-orbit: central panel of Today (focus circle, rings, list and connectors) in zui; geometry, JSON and accessibility |
| [.docs/glossario.md](.docs/glossario.md) | official terms (grant, proposal, small adjustment, change record, PRD…) |

### Agent brain

| Document | Content |
| --- | --- |
| [.docs/cerebro.md](.docs/cerebro.md) | server and project tasks, grants, change log, PRDs, agent access to projects, rule for each project's `AGENTS.md` |
| [.docs/agendamento.md](.docs/agendamento.md) | routines, rule gate, events, alerts, channels and deliveries (v2 architecture: the cockpit as the central automation and observability system) |

### Technical

| Document | Content |
| --- | --- |
| [.docs/arquitetura.md](.docs/arquitetura.md) | components, write and approval flow, collectors, degradation |
| [.docs/modelo-dados.md](.docs/modelo-dados.md) | tables, derived state, retention and backup |
| [db/schema.sql](db/schema.sql) | SQLite DDL (schema source) |
| [.docs/api.md](.docs/api.md) | live (v0.1) and planned endpoints |
| [.docs/seguranca.md](.docs/seguranca.md) | internal access, producer token, allowlist, pending authentication |
| [.docs/bancos.md](.docs/bancos.md) | SQLite databases per project, always read-only |
| [.docs/cofre.md](.docs/cofre.md) | secrets vault per project and environment (`zvault`, phase 2) |
| [.docs/componentes.md](.docs/componentes.md) | modularization and component contract |

### Tasks

Tasks and decisions live in z-cockpit (single source): `curl -s "http://127.0.0.1:9090/api/agent/context?project=z-cockpit"`. `.todo/` no longer exists.

## Where everything is

| What | Where |
| --- | --- |
| API code | [`server/`](server/) (FastAPI); service `z-cockpit.service` on `127.0.0.1:9090` |
| Published visual shell | [`web/shell/index.html`](web/shell/index.html), copied to `/opt/data/z-cockpit/www/` and served at `/cockpit/` |
| SPA (Vite + Svelte) | [`web/src/`](web/src/) — not published yet |
| Production database | `/opt/data/z-cockpit/cockpit.db` (owner `zcockpit`, mode 600) |
| Code deployment | `/opt/z-cockpit/app` (copy of the commit) and `/opt/z-cockpit/venv` |
| Service environment | `/etc/z-cockpit/cockpit.env` (outside the repo) |
| README screenshots | [`docs/images/`](docs/images/): fictional data only, never the real server |

Publishing the front end: `deploy/publish-web.sh` copies `web/app/` to `/opt/data/z-cockpit/www/app/`; the root `/cockpit/` answers 301 to `/cockpit/app/` (the old `www/index.html` stays only as a backup). A change to the API requires updating `/opt/z-cockpit/app` and restarting `z-cockpit.service`.

## Security limits (non-negotiable)

- The service listens **only** on `127.0.0.1:9090`. No `0.0.0.0`.
- No HTTP handler runs a command. Execution only through the runner, from `jobs` with `state=approved`.
- The job allowlist is closed: `run_agent`, `deploy`, `restart_service`, `backup` and `docs_write`. `docs_write` is only born from a request by `hil` with their own local session in docs management (`POST /api/knowledge/changes`), is only approved at `POST /api/knowledge/changes/{id}/approve` (same rule) and only runs in the `z-cockpit-docs-writer` runner: it writes only to `.docs/` of the repositories in the fixed list, validates with `zk` first, refuses a `.docs/` with uncommitted changes, always generates one commit with only those paths and one event, and never pushes. No other path (producer, template, routine, dispatch, generic runner) accepts `docs_write`; agents only suggest (validate and open a `proposta` task). The UI only creates a job by choosing the id of a fixed server template **or by dispatching an existing task (task id + agent + tier, closed lists); the prompt and the working directory are assembled by the server, with no text from the client.** Every job created by the UI or by a routine goes through approval: human (`hil`), or in advance through a permission of the agent that is in force (defined by `hil`, revocable, with optional weight, repositories, daily limit and expiry; without a permission in force the job waits in the queue).
- Automation means a **routine** (single clock, rule gate, events and alerts). `hil`, and agents with the `editar` action on the server, create and change routines and rules through the API. Notification channels and execution permissions are changed only by `hil`. After changing a routine, say so in the report. System cron and loose timers do not create jobs. See [.docs/agendamento.md](.docs/agendamento.md).
- Every permission belongs to Hil first. Agents receive and lose grants. Only `melchior` (in the cockpit, the user `hil`: the same person) approves jobs and reveals secrets; MALICE and SIX only read.
- No secrets in the database. Only names and references (SSH keys included: only the name).
- Restarting a container, server or unit requires Hil's "yes".

**Current state (2026-12-07):** writing requires authentication (`COCKPIT_AUTH_MODE=local`; reading is open). A human uses their own local session; an agent uses a token in `/etc/z-cockpit/agent-tokens`. See [.docs/api.md](.docs/api.md).

## Where to document

| What | Where |
| --- | --- |
| Product vision and rules | `.docs/visoes.md` |
| Design system and screens | `.docs/prd-design-system.md` and `.docs/design.md` |
| Terms | `.docs/glossario.md` |
| Brain, tasks and permissions | `.docs/cerebro.md` |
| Components and flow | `.docs/arquitetura.md` |
| Schema | `db/schema.sql` and `.docs/modelo-dados.md` |
| API contract | `.docs/api.md` |

## Tasks and decisions (z-cockpit)

Before editing any file in this project, check the tasks and decisions in z-cockpit. Hil's request is the approval: use the existing task or create one (`"status": "aberta"`), do the work and mark it `feita`, whether you run inside or outside the cockpit.

- **One task per request.** Finish what is left in the same task. Do not open new tasks for leftovers, nor tasks for Hil. What only Hil can do (pay, record, decide, test on a device) goes in one short list at the end of the report.
- **An idea Hil did not ask for:** mention it in the report. It only becomes a task if he wants it.
- **Another agent should do it:** `POST /api/tasks/{id}/dispatch` with `{"agent": "...", "tier": "..."}`. The run goes straight to the queue.

- **A small adjustment does not require a task:** it is whatever does not touch security, data, how services run or access. Examples: CSS, text, plan files, tests and auxiliary documentation.
- **Query (read):** `curl -s "http://127.0.0.1:9090/api/tasks?scope=projeto&project=z-cockpit"`, on the server machine.
- **Write:** `POST /api/tasks` and `PATCH /api/tasks/{id}` with your agent's token in `/etc/z-cockpit/agent-tokens/` (`Authorization: Bearer` header). The token never goes into a repository, prompt or log.
- Full design and permissions: `.docs/cerebro.md` in z-cockpit.

## Syncing with main

Keep everything up to date and level with origin's `main`. This applies to every agent.

- **When starting:** `git fetch` and check that the local `main` equals `origin/main`. If it is behind, update before editing.
- **When finishing:** finished work is committed and goes to `main` on origin (push), without waiting to be asked. Do not leave a commit only locally or a finished branch unmerged.
- **Tree with someone else's changes:** do not include them in your commit and do not discard them. Work in a `git worktree` and integrate through `main`.
- **Exceptions:** a branch with work in progress and a project Hil said not to merge. In those cases, say in the report what stayed out of `main`.
