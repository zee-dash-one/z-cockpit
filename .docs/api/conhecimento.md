---
id: cockpit.api.conhecimento
title: "API: knowledge (tree, search, documents and management)"
summary: "Index, tree, search and section reading (`/api/knowledge*`) and doc management (validate, propose, approve). Read when consuming the base through the API or building the editing screen."
kind: reference
tags: [api, conhecimento, docs, busca]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: knowledge (tree, search and documents)

> **TL;DR:** Reading: `GET /api/knowledge`, `/tree`, `/search`, `/doc/{id}`, `/doc?path=`. Management: `POST /api/knowledge/validate`, `POST|GET /api/knowledge/changes`, `GET /changes/{id}[/content]`, `POST /changes/{id}/approve|reject`.

## Context

The same level-by-level navigation as `zk`, served by the API, and management (create, change, delete, move) through the `docs_write` runner. Guide in [consumo.md](../conhecimento/consumo.md); management design in [gestao.md](../conhecimento/gestao.md). Part of the API reference: index in [api.md](../api.md).

## Knowledge (task 04)

### `GET /api/knowledge?project=&kind=&q=&limit=`

Flat metadata index (`project`, `kind` adr|doc|runbook = origin, `path` relative, `title`, `mtime`, `size`, `seen_at`) and, since 2026-12-06, the front matter fields of the `.docs/` nodes (`doc_id`, `doc_kind`, `summary`, `tags`, `parent`, `status`, `updated`) and `tokens` (estimate, bytes / 3.5); a legacy doc or ADR comes with them `null`. The content is never stored. `q` searches the title, the summary and the `doc_id` (LIKE with `%`, `_` and `\` escaped; maximum 100 characters, without control characters, otherwise 422). Unknown `project`: 404. The `knowledge` collector (1 h) indexes `docs/adr/*.md`, `.docs/**/*.md` (recursive, up to 4 folders, no symlink folder, no names starting with `.` or `_`), `docs/runbooks/*.md` and `RUNBOOK*.md` in the root of each project with a path; it does not follow a symlink outside the project, ignores a file above 1 MB, not UTF-8 or not regular, and removes from the index what disappeared from disk. Design in [conhecimento.md](../conhecimento.md).

### `GET /api/knowledge/tree?project=&depth=`

Tree of nodes per project (read-only, from the database): `{sampled_at, projects: [{project, root, orphans, legacy, count, tokens_total}]}`. Node: `id`, `path`, `title`, `summary`, `kind` (from the front matter), `status`, `tags`, `updated`, `bytes`, `tokens`, `issues` (count), `children_count`, `children` (in the order of the parent's links). `root` is the node of `.docs/INDEX.md` (or `null`); `orphans` are nodes the tree does not reach (absent parent or tampered cycle); `legacy` are the docs without front matter (`path`, `title`, `bytes`, `tokens`). `depth` 0 to 12 (default 12): below it `children` comes empty and `children_count` says how many there are. Without `project`, all. Unknown project: 404; parameter outside the rule: 422.

### `GET /api/knowledge/search?q=&tag=&project=&kind=&status=&limit=`

Search in the `.docs/` docs (nodes and legacy), accent-insensitive and case-insensitive: all the words in `q` must appear in the id, title, path, summary, tags or in a section title. `tag` repeatable (AND; up to 8, `^[a-z0-9][a-z0-9-]{0,31}$`), `kind` (`index|guide|reference|decision|runbook|plan`), `status` (`draft|stable|deprecated`), `limit` 1 to 200 (default 50). Response `{count, total, results: [{project, id, path, title, summary, kind, status, tags, parent, bytes, tokens, score, sections: [{anchor, title, level, tokens}]}]}`; `sections` brings up to 5 matching sections. Order: a match in id/title before summary/tags. Invalid input: 422.

### `GET /api/knowledge/doc/{id}?project=&section=&toc=` · `GET /api/knowledge/doc?project=&path=&section=&toc=`

One indexed document: whole (without the front matter), one section (`section` = anchor in the GitHub style, up to 120 characters; the section goes from the heading to the next one of equal or higher level) or only the map (`toc=1`, `content: null`). `project` is required (ids are unique per project). By id: only `.docs/` nodes and those of the [extra roots](../conhecimento/esquema.md#extra-roots); by `path`: any indexed path (legacy, ADR, runbook), compared for equality with the index. Response: `project`, `id`, `path`, `source` (adr|doc|runbook), `writable` (`false` outside `.docs/`: an extra root is read-only in management), `title`, `summary`, `kind`, `tags`, `parent`, `status`, `updated`, `bytes`, `tokens`, `sha256`, `mtime`, `indexed_at`, `stale_index` (file changed since collection), `issues` (from `zk validate`), `toc` (`anchor`, `title`, `level`, `tokens`, `summary`), `section`, `content`, `content_bytes`, `content_tokens`.

These two are the only routes that read a file on request: the path comes only from the index row (never from the client), is rejected if absolute, with `..` or outside the project after being resolved, and the file must be regular, UTF-8 and up to 256 KB. Errors: nonexistent node, path or section, project without a path or file absent/symlink to outside: 404; re-read id different from the requested one ("índice desatualizado", stale index), invalid index path or file too large: 409; input outside the rule: 422. The read routes do not write (POST/PUT/PATCH/DELETE on them: 405); writing is only through management, below.

## Doc management (phase 2)

None of these routes writes a file: the `z-cockpit-docs-writer` runner writes from the approved `docs_write` job. Rules and examples in [gestao.md](../conhecimento/gestao.md#operations-and-rules). Body error: 422 with `detail = [{field, message}]` in Portuguese; zk or path error: 422 (hash conflict: 409) with `detail = [{field, message, code, path, line?, level}]`, where `field` is `ops[i].path`, `ops[i].content`, `ops[i].base_sha256`, `ops[i]` or `ops` (problem in another file, e.g. the parent that still links). Body above 64 KB: 413.

Operation (`ops[]`, up to 10, paths without repetition): `{"op": "create", "path", "content"}` · `{"op": "update", "path", "content", "base_sha256"}` · `{"op": "delete", "path", "base_sha256", "reparent_children_to"?}` · `{"op": "move", "path", "new_path", "base_sha256", "content"?}`. `base_sha256` is the `sha256` that `GET /api/knowledge/doc` returned.

### `POST /api/knowledge/validate`

Any authenticated principal (human, agent with token; CSRF applies to cookies). Body `{project, ops, reason?}`. Response 200 `{ok, project, conflict, ops, errors, warnings}`; `ops[]` = `{op, path, new_path, base_sha256, after_sha256, bytes, tokens, id, auto, reparent_children_to}` (includes the relocated children, `auto: true`); problem = `{level, code, path, msg, line?, op, introduced}`. Project outside the writable list or without a folder: 422; unknown: 404.

### `POST /api/knowledge/changes`

Only `hil` with an own `local` session (agent, another human, stub and borrowed session: 403; without a session: 401). Body `{project, reason (3 a 200, uma linha, redigido), ops}` (reason: 3 to 200, one line, redacted). 201 with the change (below) in `proposed` and `job: {id, state: "requested"}`. 429 with 20 open changes in the project.

### `GET /api/knowledge/changes?project=&state=&limit=` · `GET /api/knowledge/changes/{id}`

Reading (follows `COCKPIT_AUTH_READS`). Change: `{id, project, state (proposed|approved|rejected|expired|applied|failed), reason, ops, plan_sha256, warnings, requested_by, requested_at, decided_by, decided_at, job_id, job: {id, state}, applied_at, commit, result_code (conflito|validacao|sujo|repositorio|git|interno), error, has_content}`. **Never returns content.** Reading expires changes whose job is older than 24 h.

### `GET /api/knowledge/changes/{id}/content`

Only `hil` (local session). `{id, state, ops: [{..., content}]}` while the change is open; afterwards 410 (content deleted).

### `POST /api/knowledge/changes/{id}/approve` · `/reject`

Only `hil` (local session), empty body. `approve` revalidates against disk (file changed or rule broken: 409 with a `detail` of problems) and moves the job to `approved`; `reject` rejects the job and deletes the content. Change not in `proposed`: 409. `POST /api/jobs/{id}/approve|reject` on a `docs_write`: 409 (only through here).
