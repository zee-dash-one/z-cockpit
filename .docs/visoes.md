---
id: cockpit.visoes
title: "Views: the product"
summary: "The cockpit's five views (Hoje, Portfólio, Agentes, Infra and Quotas, Conhecimento), RAG health rules and KPIs. Read when touching screens, health signals or what each view shows."
kind: reference
tags: [visoes, produto, rag, kpis, ui]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Views: the product

## Context

A cockpit, not a single panel. Five views over the same base, each with an audience and a moment of use.

**TL;DR:** [Hoje](#1-hoje) (Today) is the main screen (max. 3 active projects); [health rules](#health-rules-computed-rag) use the user's threshold bands; [Portfólio](#2-portfólio) (Portfolio), [Agentes](#3-agentes-de-ia) (Agents), [Infra](#4-infra--quotas), [Conhecimento](#5-conhecimento--decisões) (Knowledge) and [KPIs](#kpis-at-most-these) follow.

## The five views

| View | When you use it | Goal |
| --- | --- | --- |
| **Hoje** (Today) | daily | focus, blockers, approvals and alerts |
| **Portfólio** (Portfolio) | weekly | project health, stage, next action |
| **Agentes de IA** (AI agents) | operational | executions, failures, queue, quota, approvals |
| **Infra & Quotas** | operational | homelab, backups, certificates, free tiers, deploys |
| **Conhecimento** (Knowledge) | when needed | ADRs, runbooks, incidents, prompts |

Each project has a **micro-dashboard per template** (SaaS, Game, Bot, Infra), never its own dashboard. A template is **configuration** (which widgets, which fields), not code.

## 1. Hoje

The most important screen. Layout in two bands:

```
[ Hoje ]
[ Hero: circle of the project in focus (background capture, stage, operation,
  movement, age) with the next action | menu of the 3 active projects with details ]
[ Attention and priorities (alerts, blockers, deadlines) | Agents and project counts ]
```

The hero has a space reserved for the featured background image. Without a capture, the circle uses a neutral typographic identity, never an invented image. Selecting a project in the menu switches the focus, without activating, executing or changing priority.

Approvals, stalled projects and quick actions come in through the attention list and the agents panel; they are not a new block on the screen.

Quick actions that execute something (deploy, run agent, backup) **do not execute**: they create a `job` from a **fixed template defined on the server**. The UI sends only the template id, never content, and the job enters the approval queue like any other.

**Golden rule:** at most **3 active projects**. The rest stay in the *parking lot*, with a monthly review. Without this the dashboard becomes a graveyard of cards.

`is_active` is the field that sustains the rule. The UI warns when going past 3, but does not block: the decision is Hil's.

### Health rules (computed RAG)

Two axes, because "healthy and stalled" is the most common state and a single RAG hides it.

**The bands below are factory defaults, not fixed rules.** The user defines what is warning (yellow) and danger (red): the yardstick is single, lives on the server (`ui_settings`, key `signal_thresholds`, only what differs from the default), is edited at `/cockpit/config/` or via `PUT /api/settings/thresholds` (only the human owner) and applies equally to the project RAG and to the Infra screen. Each signal can be turned off: it leaves the RAG and shows as "desligado" (off) in the reason. The reason of each signal states the band used (e.g. "92% do limite (perigo acima de 90%)" (92% of the limit, danger above 90%)).

Exact edges: in increasing signals (quota, disk, commit, backup, database, rotation), a value below the warning is green, from the warning to the danger (inclusive) is yellow and above the danger is red. In the certificate (inverted), more days than the warning is green, from the danger to the warning (inclusive) is yellow and less than the danger is red. In uptime, consecutive failures equal to or above the warning are yellow and equal to or above the danger, red. In deploy, more days than the limit is yellow (red is still "last deploy failed").

| Signal | Green | Yellow | Red |
| --- | --- | --- | --- |
| deploy | last ok | >7 days without deploy | last failed |
| uptime prod | 100% | 1 failure | 3 consecutive failures |
| backup | <3 days | 3–7 days | >7 days |
| database | `quick_check` ok, <80% of budget | 80–100%, high WAL, fragmentation | corrupted, no backup, does not open |
| secrets (phase 2) | required ones present, rotation up to date | rotation at 80% of the deadline, vault locked | missing, rotation overdue |
| certificate | >14 days | 7–14 days | <7 days |
| quota (agent quota) | <70% | 70–90% | >90% (the Infra screen uses the same yardstick) |
| server disk (`disk`) | <80% used | 80–90% | >90% (server signal, used by the alerts; does not count in each project) |
| network (probe) | responds, <300 ms | 1 consecutive failure, or latency 300–2500 ms | 3 consecutive failures, or >2500 ms |
| commit | <7 days | 7–14 days | >14 days |
| next action | defined | empty, project in the parking lot | empty, active project (`is_active=1`) |

```
Operation = worst(deploy, uptime, backup, cert, quota, database, secret)
Momentum  = worst(commit, next action)
RAG       = worst(Operation, Momentum) + reason (which axis pulled it)
```

The "secrets" signal only enters the calculation when the vault (phase 2) exists; until then, it stays out of Operation. `.env` drift is **not monitored** and stays out of the MVP.

Network (`infra.network`: Tailscale and the owner's probes) is a **server** signal, without a project: it does not enter the Operation of each project. It goes to Hoje (`network_alerts`, warning) and to `server_health`, and only when red with fresh data; network without data, stale or without targets is `unknown`/`na`, never green (see [infra-rede.md](infra-rede.md)). Quota is a server signal (agents), not a project's: it enters the Operation of the active projects. A project's backup is that of the service with the project's name; without a backup with that name, the signal does not apply. Only uptime has hysteresis (3 consecutive failures, counted in collection order).

`unknown` is a valid state: a collector that has not run in the last 24h is not "all ok". A health failure only brings the status down after 3 consecutive collections (hysteresis).

### Cognitive load

`load = ativos + aprovações pendentes + incidentes abertos + ativos sem próxima ação` (active + pending approvals + open incidents + active without a next action)

A single number, shown at the top. It serves for you to notice that you have taken on too much context.

## 2. Portfólio

**Layout:** detail of the chosen project on the left (name, remote, path, size, health, next action); databases and tasks on the right; below, the list of all projects with a summary and an actions menu per row.

Filterable table, one row per project.

| Field | Example |
| --- | --- |
| Project | `devotio` |
| Category | SaaS / Game / Bot / Infra / Devotional / Other |
| Stage | Idea, Prototype, MVP, Beta, Production, Maintenance, Archived |
| Health (RAG) | Green/Yellow/Red + short reason |
| Next action | "Configurar Stripe sandbox" (Set up Stripe sandbox) |
| Next milestone | "Beta fechado em 15/01" (Closed beta on 01-15; table `milestones`) |
| Last commit/deploy | date |
| Repo / Deploy / Runbook | links |
| Quota | % of the agents' quota; free tier: "not monitored" in the MVP |
| Databases | 3 SQLite (2.4GB), 1 corrupted |
| Secrets (phase 2) | dev 8/8, homol 8/8, prod 7/8 (1 expired) |
| Current risk | "Supabase perto do limite" (Supabase near the limit) |
| Review | date of the next review |

**Next action is the field that sustains the cockpit.** If updating it takes more than 10 seconds, in two weeks the table lies. That is why it has two cheap paths: inline editing in the table and the command `proj next <slug> "..."` in the terminal.

## 3. Agentes de IA

Each execution becomes a row in `agent_runs`:

- project, task, agent (Claude / Codex / Gemini / OpenCode / Antigravity), model
- status: queued, running, success, failure, awaiting approval
- duration, tokens, quota consumption, rate limit
- generated artifact (PR, file, image, audio)
- summarized error
- human approval (who, when)

KPIs:

- success rate per agent/model
- mean time to fix
- approval queue
- failures per project
- 9router health: **not monitored** (no collector; out of the MVP)

The value is in **"what needs your approval"**, not in logs. A destructive action is never a direct button. Only `melchior` approves; MALICE and SIX see the panel in read mode (see [seguranca.md](seguranca.md)).

**Layout:** one card per agent, in a list or grid. On the left, image, name, nickname and the `/usage` (used, limit, left, renews, monthly fee). In the right corner, the three main numbers (state, pending items, failures) and four summarized menus: executions, pending approvals, errors and logs, history.

## 4. Infra & Quotas

- Homelab: CPU/RAM/disk, uptime, stopped containers (consumes `zlab-dashboard`)
- Databases: size, growth, fragmentation, WAL, integrity and backup per project
- Vault (phase 2): secrets per project and environment, overdue rotation, missing ones, vault locked
- Backups: age of the last backup per service
- Certificates/TLS
- Deploys: last status per project

Without a collector, shown as **"not monitored"** and out of the MVP: DNS, free tiers (Cloudflare, Supabase, Convex, Firebase), web terminal (accesses and authentication failures), 9router and `.env` drift.

Do not build from scratch what already exists. `zlab-dashboard` covers the host basics; Uptime Kuma comes in only if history and external alerting are needed. Prometheus/Grafana is overkill for one box and one user.

## 5. Conhecimento / Decisões

- ADR as markdown in `docs/adr/NNN-titulo.md` inside each project, indexed by the collector
- Existing runbooks and `.docs/`, indexed (without an editor)
- Incidents and decisions as `events`

Do not build a wiki. The index reads what is already versioned.

## KPIs (at most these)

- active projects vs. parking lot
- projects without activity for >14 days
- next action defined? (yes/no)
- RAG health per project
- agents: success / failure / approval queue
- agent quotas >80% (free tier: not monitored in the MVP)
- databases corrupted or without backup
- secrets missing or expired (phase 2)
- backups >7 days
- certificates <14 days
- failing deploys
- cognitive load

Avoid "% complete" as a main KPI. In a project with AI and moving scope, it misleads.
