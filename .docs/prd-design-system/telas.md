---
id: cockpit.design.prd.telas
title: "Design system: screens and content priority"
summary: "Goal and modules of Hoje, Portfólio, Agentes, Infra & Quotas and Conhecimento, plus the content priority order decided on 2026-12-01. Read it when drawing or changing what a screen shows."
kind: reference
tags: [design, telas, prioridade]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: screens and content priority

## Context

Section 7 of the PRD: what each of the five screens must answer. Only Hoje (Today) has section detail in the spec; the others have a functional module. The [content priority](#71-content-priority-decided-by-hil-2026-12-01) (Hil's decision, 2026-12-01) orders the panels of projects and agents. The prototype that implements this is described in [prototype](prototipo.md); the current interface standard is in [principles](../principios-ui.md).

## 7. Screens

**VERIFIED** (spec 3, 4, 5). The Hoje screen is the only one with section detail in the spec. The others only have a functional module. The "what appears first" in the other four is PROPOSAL based on `design.md` and spec 5.

## 7.1 Hoje (Today)

**Goal:** say what deserves attention now.

**Appears first:** the focus core with the selected project and its next action. Then the active rail and the attentions.

Sections:

| Section | Role | Data source |
| --- | --- | --- |
| **FocusController** | holds the selected entity and origin. Selecting does not change the rule of three, does not start agents, does not change priority. On entry it recovers the previous valid focus; otherwise it picks an active one or shows empty. Refresh does not steal focus. Critical signals, never selects by itself. | interface state |
| **ProjectFocus** | core with name, stage, operational health, movement, next action, data age | `GET /api/today` (`active`), `GET /api/projects` |
| **ActiveProjectRail** | up to three active, two states per item, selection by click or keyboard | `GET /api/today` |
| **DailyAttention** | alerts, blockers and next actions, sorted by severity, due date and human priority, without duplicating origin and entity | alerts: **planned** (`GET /api/alerts`). Today: `warnings` from `/api/today` and active projects without a next action |
| **AgentInbox** | requests awaiting a decision, with inspection before approving | **planned** (`GET /api/jobs`, `POST /api/jobs/{id}/approve`). Task proposals exist: `POST /api/tasks/{id}/approve` |
| **InfraPulse** | network, backup, databases, certificates, quotas, with state and last observation | **planned** (`GET /api/server/health`) |
| **FocusCapacity** | active against the limit of three, fridge, monthly review | `GET /api/today` (`active`, `parking_lot_count`, `warnings`) |

Notes:

- **VERIFIED** The API returns `rag` (red, yellow, green) per project. The spec asks for two axes: operational health and movement, plus freshness. `rag` does not cover that. **PENDING:** the API needs to expose health and movement, or the interface shows only what exists and marks the rest as "sem coleta" (no collection). Do not derive health from `rag`.
- **VERIFIED** `FocusCapacity` shows "geladeira" (fridge) in the image. The API calls it `parking_lot`. See decision 2.
- The image shows percentages ("op 100% | prog 68%"). **DECISION** they are illustrative. Without a real metric, show an em dash or a qualitative state.
- The rail layout (cards, list, stage) already exists: `GET/PUT /api/settings/today_layout`. **VERIFIED**

## 7.2 Portfólio (Portfolio)

**Goal:** see all projects and edit them inline.

**Appears first:** the project list, with name, stage, active, health and next action. The selected project opens in the detail.

- Inline editing with validation and conflict (spec 5). The API accepts `next_action`, `next_action_at`, `stage`, `is_active`. **VERIFIED**
- Selecting only highlights the row. Nothing is executed (design.md).
- Archived ones are left out by default: `include_archived=false`. Archiving does not delete (spec 4). **Archiving has no endpoint**: `stage: arquivado` (archived) is editable, but there is no dedicated route. Treat it as a stage edit.
- Data: `GET /api/projects`, `PATCH /api/projects/{slug}`.

## 7.3 Agentes (Agents)

**Goal:** see what the agents do, propose and await approval for.

**Appears first:** requests awaiting a decision, before the history.

- Sections (spec 5): executions, proposals, permissions, approvals, errors, logs and history.
- Approving requires inspection, visible scope, and distinguishes decision from execution (acceptance criterion).
- **Planned:** `GET/POST /api/agents`, `POST/DELETE /api/grants`, `GET /api/jobs`. Only Hil registers agents and grants.
- Today only task proposals exist (`status: proposta` (proposal), `proposed_by`) and `POST /api/tasks/{id}/approve`. The rest shows "sem coleta".
- Nothing is executed on this screen. The menus are read shortcuts (design.md).

## 7.4 Infra & Quotas

**Goal:** know whether the homelab is healthy and has quota.

**Appears first:** aggregate state and the items that are not healthy, with observation age.

- Sections (spec 5): inventory, checks, backups, certificates, databases, quotas, temporal evidence.
- Each collection has its own result and origin.
- A collection failure preserves the previous snapshot with age and reason.
- Data: **planned** (`GET /api/server/health`). Today only `GET /api/health`, which describes the service itself, not the server.

## 7.5 Conhecimento (Knowledge)

**Goal:** consult decisions, runbooks and incidents linked to projects, services and executions.

**Appears first:** search field and recent items.

- Consultation and search. Human editing when authorized (spec 5).
- Data: **planned** (`GET /api/projects/{slug}/decisions`, `GET/POST /api/projects/{slug}/docs`, `GET/POST /api/projects/{slug}/changes`). There is no route for runbooks or incidents in the current API.

---

## 7.1 Content priority (decided by Hil, 2026-12-01)

Order of importance in the panel of projects and agents. It answers two questions: "what do I do now?" and "does any agent need me?".

| # | Content | Why | Available data |
| --- | --- | --- | --- |
| 1 | Next action per project and the day's attentions | core of the panel | yes (API) |
| 2 | Pending agent approvals, with inspection | the only point where Hil acts on an agent; if hidden, the agent stalls without notice | no (task 03) |
| 3 | Quota of each agent: used, limit, remaining, renews | without this, the agent stops at the limit with no prior warning | no (agent collection) |
| 4 | Agent executions, errors and logs | answers what ran, what failed and why | no (agent collection) |
| 5 | Data age on each panel ("há 3 min" (3 min ago) or "sem coleta") | prevents trusting old green | partial (API age) |
| 6 | Limit of three active and fridge, with explicit choice | keeps focus | yes (API); choice on screen pending |

**Can wait:** detail of databases and tasks inside Portfólio, the Conhecimento block, infrastructure beyond the host, and the vault (phase 2).

**Missing in the prototype, to be added when possible:**
- filter or search in Portfólio, when the list grows;
- date of the next review of each project (already exists in the API), so a stopped project is not forgotten.

**Implementation order:** 1 and 6 first (data already exists). Then 2 and 4, when the approval queue and agent collection exist. 3 together with quota collection. 5 on all panels, from the start.
