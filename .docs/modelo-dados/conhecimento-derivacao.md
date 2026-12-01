---
id: cockpit.modelo-dados.conhecimento-derivacao
title: "Data model: knowledge and derivation"
summary: "Tables of the knowledge index and the values computed in the API (not stored). Read when reading current state, RAG or the docs index."
kind: reference
tags: [modelo-dados, conhecimento, derivacao]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-28
---

# Data model: knowledge and derivation

## Context

Knowledge tables (index of `.docs/`) and the list of what is computed in the API instead of stored. See [conhecimento.md](../conhecimento.md).

## Knowledge

| Table | Contents |
| --- | --- |
| `decisions` | ADR index: markdown path, title, date |
| `knowledge_docs` | index of the `knowledge` collector (ADRs, `.docs/` recursive, runbooks): `kind` (origin), `path`, `title`, `mtime`, `size`, `seen_at` and, on `.docs/` nodes, the zk front matter: `doc_id` (unique per project, partial index), `doc_kind`, `summary`, `tags_json`, `parent_id`, `status`, `updated`, plus `tokens`, `sha256`, `issues_json` (up to 10 problems from `zk validate`) and `child_order` (2026-12-06) |
| `knowledge_sections` | section map (`##`, `###`) of each `.docs/` doc: `ord`, `anchor`, `title` (redacted), `level`, `bytes`, `tokens`; cascade deletes with the doc |
| `knowledge_changes` | doc management (phase 2): a change proposed by `hil`. `project_id`/`project_slug`, `repo_path` (validated real folder), `reason` (redacted), `ops_json` (metadata: op, paths, sha256 before/after, bytes, tokens, id, `auto`), `content_json` (contents, **only while open**; becomes NULL in the final state), `plan_sha256` (goes in the job payload), `warnings_json`, `state` (proposed, approved, rejected, expired, applied, failed), who requested and decided, `job_id`, `commit_sha`, `result_code`, `error`. No FK (history survives). Triggers: plan, target and authorship immutable; content can only be erased; job set once; final state does not change |

It does not store the text (exception: the proposed content of an open change, erased when it ends). The versioned file in the repository is the source; the route `GET /api/knowledge/doc` reads the file on request. `jobs.kind` gained `docs_write`: the migration recreates `jobs` with the new CHECK (same ids, columns, indexes and triggers), as it already did with `routines`. See [conhecimento.md](../conhecimento.md).

## Derivation (computed in the API, not stored)

| Value | Rule |
| --- | --- |
| `last_commit` | most recent row of the git collector |
| `uptime` | proportion of `checks.ok` in the window (24h/7d) |
| `tls_days_left` | most recent `certs` per host |
| `rag.operation` | worst signal among deploy, uptime, backup, cert, quota, database, secret |
| `db.health` | worst signal among the project's `sqlite` databases (see [bancos.md](../bancos.md)) |
| `vault.health` | worst signal among the project's secrets (see [cofre.md](../cofre.md)) |
| `db.growth_24h` | current `size_bytes` minus that of 24h ago |
| `next_milestone` | milestone from `milestones` with null `done_at` and smallest `due_at` |
| `rag.momentum` | worst of commit and next action (empty: red if active, yellow if in the parking lot) |
| `rag.level` | worst of the two axes |
| `load` | active + approvals + open incidents + active ones without next action |

None of this is a column. If the rule changes, the history remains valid.
