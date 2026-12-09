---
id: cockpit.fonte-unica
title: "Rule: a single source of truth for each data item"
summary: "Every data item in the cockpit, external ones above all, has one source; the rest reads from it. Defined sources and copies to remove. Read before adding a list, constant or table."
kind: decision
tags: [regra, fonte-unica, agentes, limites, prds, docs, saude]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Rule: a single source of truth for each data item

## Context

Hil's decision on 2026-12-09. Any data or information in the cockpit, **above all what comes from outside** (agents, usage limits, knowledge docs, PRDs, server health and status), has **a single source**. Everything else (API, screens, tests, routines, prompts) reads from that source; nobody copies the value into a list, constant or text of their own. Read this before creating a fixed list, constant, table or screen that shows data that already exists somewhere else.

## The rule

1. **One data item, one owner.** Before storing or showing something, find out where it already originates. If it exists, read it from there. If it does not, create the source once and record it here.
2. **The owner is whoever measures or decides**, not whoever displays: an agent's limit is what the agent or the provider reports; the list of agents is the executor registry; a doc's text is the file in `.docs/`.
3. **A copy is only ever a disposable cache**, with the source named next to it and no way to diverge: if the source changes, the copy changes by itself or disappears.
4. **Never invent a value.** Without a source there is no number: the screen shows "sem medição" (not measured), not zero and not a guessed cap.
5. **A test enforces the rule:** a test reads the source and checks that no screen or route repeats the list by hand.

## Defined sources

| Data | Single source | Who reads it |
| --- | --- | --- |
| List of agents and types | executor registry (`server/executors.py`: types; `executors` table: enabled agents) | routes and screens, through `GET /api/executors` |
| Limit and usage of each agent | `quotas` table (one collector per provider, one limit per provider) | Quotas, Agents, agents icon, alerts |
| Warning and danger bands | `settings/thresholds` (set by the user) | every screen |
| Knowledge docs of the projects, and PRDs | `.docs/` files of each repository, indexed by `zk` (PRD = doc with the `prd` tag) | Knowledge screen, PRDs screen, agent context, search |
| Server health and status | collectors writing to the cockpit database | Today, Infra, alerts |

## Where each source is defined

- **List of agents:** only `server/executors.py` (`TYPES`) writes it, with the fields `on_request`, `direct`, `provider`, `quota_prefixes` and `ask_first`. `jobs_core`, routines, alerts and the wrapper derive from it; the screens read the registry through `GET /api/executors` (empty lists until the response arrives, no factory list). Tests: `tests/blue/test_single_source_agents_blue.py` and `web/app/test/single-source.test.js` (they block any list written by hand).
- **MALICE's limit:** it uses the OpenRouter accounts of 9router. The source is `quotas` (`openrouter-<conta>:requests`, limit from the `quota_contas` registry); the agent registry says those prefixes belong to it. The fixed "0 of 2000" is gone from the Quotas screen: with no data it shows "sem medição" (not measured).
- **9router status:** comes from the `ninerouter` collector, not from a fixed word.
- **PRDs:** the project's `.docs/`. A PRD is a doc with the `prd` tag in its header (`server/api_prds.py`; `GET /api/projects/{slug}/prds`); the PRDs screen, the Portfolio and the `prds` field of the agent context read from there.

**Not surveyed yet:** server health and status (whether any data reaches the screen by two paths) and the warning/danger scale.

**Default OpenRouter cap:** `DEFAULT_LIMITS` (1000 per account) in `server/collectors/ninerouter.py` is the value Hil registered for accounts outside `quota_contas`; it stays as the only place that holds it.
