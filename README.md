# z-cockpit

Personal portfolio and operations cockpit for a homelab, and **shared brain of its AI agents**: tasks, decisions, routines, alerts, quotas and project memory. Agents propose and execute within rules; the owner approves.

The goal is not to measure everything. It is to reduce the number of active contexts and show the right next step.

> State verified on 2026-12-22. Numbers read from the local API in read-only mode. Features marked "pending" are not live.

## Screens

The interface is in Portuguese. Every project, task, number and address below is **fictional**: the screenshots come from a demo instance with made-up data, not from the real server.

**Hoje (Today):** the project in focus, its next action, what needs attention and what is waiting for approval.

![Today screen: focus ring with the project Atlas Store, list of active projects and cards for infrastructure, attention items and pending approvals](docs/images/today.png)

**Agentes · Fila (Agents · Queue):** the work requested from the agents. Nothing waiting for approval runs before the owner decides.

![Job queue: two jobs waiting for approval with Approve and Reject buttons, one running, one failed and three finished](docs/images/approvals.png)

**Agentes (Agents):** failures, approvals and usage of each agent against its plan limit.

![Agents dashboard: counters for failures, approvals and running jobs, and cards with the quota of Claude, Codex, Gemini and OpenCode](docs/images/agents.png)

**Rotinas (Routines):** the internal clock, with the reason shown when the rule gate skips a run.

![Routines screen: three routines with their schedule, next run and last result, one of them skipped by the rule gate](docs/images/routines.png)

**Infra & Quotas:** network, CPU, memory, disk, services, backups and certificates in one place.

![Infra dashboard: alert list, mirrored traffic charts and tiles for CPU, memory, disk, services and containers](docs/images/infra.png)

## What it already does

- **Five views over a single SQLite database:** Today (focus, blockers, approvals), Portfolio, AI Agents, Infra and Quotas, Knowledge and Decisions.
- **Task brain:** server and project tasks, of the types simple, complex and recurring. Agents read the context through the API and create or complete tasks according to their grant.
- **Agent proposes, human approves:** an agent without permission to create generates a `proposta` (proposal), which becomes a task only after approval. Changing an agent's key, for example, is an action reserved for the authenticated owner.
- **Grants per agent and per action** (create, complete, edit), per project or for all of them, revocable on screen.
- **Controlled execution:** jobs from a closed allowlist (`run_agent`, `deploy`, `restart_service`, `backup`, `docs_write`, `script`). No HTTP request runs a command; the screen creates a job from a fixed server template, and approval comes from a human, from a revocable permission of the agent (with a daily limit and an expiry date) or from an already approved routine.
- **Routines, rules and alerts:** a clock evaluates the routines, a rule gate with a closed vocabulary decides whether they run (window, one at a time, daily limit, pause on failure, approval, notify only), and alerts have severity, channels and resolution by event.
- **Agent quotas:** plan limit and usage per provider (Claude, Codex, Grok, Antigravity, OpenCode) on the Infra and Quotas screen.
- **Knowledge in levels:** each project's `.docs/` is indexed by `zk` (`find`, `show`, `--section`), with a search that is cheap in tokens for agents and people.
- **Docs management (`docs_write`):** writes only to `.docs/`, validates with `zk`, makes its own commit and never pushes.
- **Databases per project, always read-only:** size, growth, WAL, integrity and backup.
- **Registered agents:** each with its own token and its own SSH key (only the key's name is in the database; the material stays outside). Six today: Claude, Codex, Gemini, Grok, MALICE and OpenCode.
- **User-defined thresholds:** what counts as warning and what counts as danger is configured by the owner, never fixed in the code.
- **Honesty on screen:** every widget has a fallback and a "desatualizado há X" (stale for X) badge. Without a source there is no number: the screen shows "sem medição" (not measured), never zero or a guessed cap.

## Numbers (local API, 2026-12-22)

- 199 tasks: 133 done, 35 open, 22 discarded, 8 proposed, 1 in progress.
- 6 registered agents; 8 routines (7 enabled); 22 monitored projects.
- 77 alerts: 75 resolved, 2 open.
- Finished agent jobs (`run_agent`): 163 of 185 completed (88%). Most approvals come from the owner; a smaller part comes from a revocable permission of the agent.
- More than 1,700 test functions in Python (`tests/blue` for behavior, `tests/red` for abuse) and hundreds of interface cases in `web/app/test`. The suite run was not re-verified in this review.

## Closed decisions

| Topic | Decision |
| --- | --- |
| Frontend | The screen published at `/cockpit/app/` is HTML, CSS and native ES modules, with no build, on top of [zui](.docs/zui.md); served by nginx, it opens even with the API down. There is also a Svelte/Vite front end in `web/src` |
| Backend | Python/FastAPI in one process, loopback only, behind nginx, with its own system user |
| Data | SQLite in WAL mode; schema source in [`db/schema.sql`](db/schema.sql) |
| Writing | The screen reads and edits; an action that executes something becomes a job from a fixed template and goes through the approval queue |
| Authentication | Agent token stored as a hash; local human login with CSRF protection by origin; OIDC and passkeys **pending** |
| Roles | The owner approves and reveals; agents write only within their grant |
| Access | Internal (local network and Tailscale), at `/cockpit/` |
| Vault | Separate component (`z-vault`); the cockpit stores only metadata |
| Data items | A single source of truth for each data item ([rule](.docs/fonte-unica.md)) |

## Principles

1. **Cheap to maintain.** If a collector dies, the screen says it died instead of lying.
2. **"Today" is calculated, never curated.** The rule is to keep up to three active projects in focus and the rest in the *parking lot*; the interface warns when you go over, but does not block (today there are more than three).
3. **The screen approves; it does not compose commands.** The runner only runs jobs from an allowlist.
4. **Test before code.** Behavior and abuse have separate suites.

## How it runs

```
browser (local network / Tailscale)
  └─ /cockpit/            nginx: static shell + snapshot.json
       └─ /cockpit/api/   FastAPI (loopback)
            ├─ SQLite (WAL)
            ├─ collection timers: collectors and snapshot.json
            ├─ tick and notifications: routines, gate and alerts
            └─ runner: approved jobs from the allowlist
```

## Known limits

- Used by a single person, with no multi-user support.
- OIDC and passkeys do not exist yet.
- There are real operational failures in the numbers above (failed agent jobs, alerts for services that were down). The cockpit records them; it does not hide them.
- The knowledge and job listings in the API have a cap; the exact total count is not verified.

## Documentation

Start with [`AGENTS.md`](AGENTS.md) and [`.docs/INDEX.md`](.docs/INDEX.md) (map by levels). To search: `python3 zk find --q <terms>` → `zk show <id> --toc` → `zk show <id> --section <anchor>`; do not use `grep -r` in `.docs/`. The docs are in English; file names and ids are in Portuguese because code and other repositories point to them.

| Subject | Where |
| --- | --- |
| The five views, signal rules and KPIs | [`.docs/visoes.md`](.docs/visoes.md) |
| Task brain, grants and agent access | [`.docs/cerebro.md`](.docs/cerebro.md) |
| Routines, rules, events and alerts | [`.docs/agendamento.md`](.docs/agendamento.md) |
| Architecture, write flow and collectors | [`.docs/arquitetura.md`](.docs/arquitetura.md) |
| Data model | [`.docs/modelo-dados.md`](.docs/modelo-dados.md) and [`db/schema.sql`](db/schema.sql) |
| API | [`.docs/api.md`](.docs/api.md) |
| Security, authentication and execution | [`.docs/seguranca.md`](.docs/seguranca.md) |
| Databases per project | [`.docs/bancos.md`](.docs/bancos.md) |
| Secrets vault | [`.docs/cofre.md`](.docs/cofre.md) |
| Single source of truth | [`.docs/fonte-unica.md`](.docs/fonte-unica.md) |
| Design, design system and zui | [`.docs/design.md`](.docs/design.md), [`.docs/prd-design-system.md`](.docs/prd-design-system.md), [`.docs/zui.md`](.docs/zui.md) |
| Glossary | [`.docs/glossario.md`](.docs/glossario.md) |
