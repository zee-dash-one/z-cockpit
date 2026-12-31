---
id: cockpit.agendamento.catalogo
title: "Catalog of routines and scripts"
summary: "Live lookup by name of routine, script, project or trigger. Shows path, calls, next steps and gaps."
kind: reference
tags: [rotinas, scripts, catalogo, automacao]
parent: cockpit.agendamento
status: stable
updated: 2026-12-29
---

# Catalog of routines and scripts

## Context

Use the knowledge lookup to find out which script a routine fires and to follow the recorded calls. The **Rotinas** (Routines) screen (`#/rotinas`) shows the summary, the configured schedule and the links to the **Scripts** catalog (`#/scripts`).

## Querying

`GET /api/knowledge/automation?q=<termos>` follows the read permissions of the knowledge base. Without `q`, it lists the whole inventory. The search combines terms from name, path, description, project, trigger, call and next step. Example: `package.json` finds the script that this file fires. The ordinary search at `GET /api/knowledge/search?q=<termos>` finds this document when the live inventory matches the query.

- `routines` carries name, description, action, target, projects and the paths of the scripts in the known chain. To read the current frequency, open the routine or query `GET /api/routines/{id}`.
- `scripts` carries name, path, description, project, who calls it, what it calls, triggers and the recorded next steps. A relative path starts from the project repository. An absolute path comes from the installed target or from the operational reference in the catalog. The **Scripts** screen (`#/scripts`) shows these fields in the detail and in the search.
- `gaps` flags a missing summary, a target without a path in the runner configuration, a missing description or project and internal calls without documentation. The query includes disabled routines and configured scripts with no associated routine.

The candidate scripts of every project come from an inventory file that exists only on the server (`COCKPIT_SCRIPT_CANDIDATES`, default `/opt/data/z-cockpit/script-candidates.json`), because it lists paths of private projects. `tools/build-script-candidates.py` regenerates it; without the file, the catalog shows only the configured targets and the documented calls.

Hand-kept details of those scripts (description, calls, who calls them and next steps) live in a second server-only file, for the same reason: `COCKPIT_SCRIPT_CATALOG`, default `/opt/data/z-cockpit/script-catalog.json`. All keys are optional:

- `project`, `root` and `folder`: the project whose scripts can be edited by name, its folder on disk and the scripts folder inside it. `scripts` is ignored unless the three are present.
- `scripts`, `targets`, `related` and `overrides`: details by script name (or by path, in `overrides`), with `description`, `calls`, `called_by`, `after`, `project` and `path`. A `related` script with `calls` joins the chain like any other; without them it keeps the gap "Chamadas internas a documentar". In `called_by`, also record callers that are not scripts, such as a systemd user service.
- `labels`: display name by project slug.

The current configuration provides the routines and the runner targets. The catalog provides the metadata and the known calls. Reading neither opens nor executes scripts.

## Following a chain

Search for the routine name, a script name or the project. A routine selects a runner target; the target's script leads to the scripts it calls, in order. Open any of them in the catalog to check its calls and next steps.
