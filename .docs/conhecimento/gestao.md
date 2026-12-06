---
id: cockpit.conhecimento.gestao
title: "Docs management: create, change, delete and move (phase 2)"
summary: "How the screen writes docs: hil request, approval, docs_write job in its own runner, zk validation, hash conflict and commit. Read before touching management or the edit screen."
kind: reference
tags: [conhecimento, gestao, seguranca, jobs]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-29
---

# Docs management: create, change, delete and move (phase 2)

## Context

The HTTP handler never writes a file: it validates and stores a request; its own runner (job `docs_write`, unit `z-cockpit-docs-writer`, user `zcockpit`, no network) revalidates, writes into `.docs/`, rebuilds `_index.json` and makes the commit. Flow in [Flow](#flow); rules in [Operations](#operations-and-rules); runner in [Runner](#runner); route contract in [api/conhecimento.md](../api/conhecimento.md#doc-management-phase-2). Code: `server/knowledge_ops.py`, `server/api_knowledge_changes.py`, `server/docs_writer.py`.

## Flow

1. **Validate (optional, any authenticated):** `POST /api/knowledge/validate` returns the problems by code and line, without writing. The screen calls it on each edit; an agent uses it to check a suggestion.
2. **Propose (only `hil`, own local session):** `POST /api/knowledge/changes` with `{project, reason, ops}`. The server validates again, writes the row in `knowledge_changes` (content only while open) and a `docs_write` job in `requested` with payload `{change_id, plan_sha256}`.
3. **Approve:** `POST /api/knowledge/changes/{id}/approve` (same rule). Revalidates against the disk (409 if the file changed) and moves the job to `approved`. Reject: `/reject`. Without a decision within 24 h: `expired`.
4. **Write:** the runner takes the approved job, revalidates everything and makes the commit. The change becomes `applied` (with `commit`) or `failed` (with `result_code`). The content is deleted from the database in the final state; the `knowledge` collection is requested next.

Example, create a node and link it in the parent (the parent must link the child so the tree stays navigable):

```json
{"project": "z-cockpit", "reason": "passo a passo do zk",
 "ops": [{"op": "create", "path": ".docs/conhecimento/passos.md", "content": "---\nid: cockpit.conhecimento.passos\n..."},
         {"op": "update", "path": ".docs/conhecimento.md", "content": "...", "base_sha256": "<sha256 lido>"}]}
```

## Operations and rules

| `op` | Fields | Rule |
| --- | --- | --- |
| `create` | `path`, `content` | file absent |
| `update` | `path`, `content`, `base_sha256` | content different from the current one |
| `delete` | `path`, `base_sha256`, `reparent_children_to?` | never the root; a node with children only with the children's destination |
| `move` | `path`, `new_path`, `base_sha256`, `content?` | same id in another file; never the root |

- **Path:** relative to the repository, starts with `.docs/`, ends in `.md`, parts `[A-Za-z0-9._-]` not starting with `.` or `_`, up to 4 folders, without `..`, `.` or `//`, up to 200 characters; no existing part may be a symlink. `_index.json` is never an operation path (the runner rebuilds it).
- **Content:** up to 16 KB, UTF-8, LF only (no CR or control). It must become a valid node: front matter of the [schema](esquema.md) (legacy without front matter is refused), `## Context` or `## Contexto`, budget.
- **Validation:** the resulting corpus is assembled only in memory (`zk.overlay`) and compared with the current one. It refuses every **new error** from zk (in any file) and every error in a written file; warnings go back to the screen. Deleting a leaf that the parent links gives `link.broken` in the parent: the change must alter the parent together. Moving likewise for whoever links the old file.
- **Children:** `delete` with `reparent_children_to: <id>` makes the server rewrite each child's `parent:` line (extra operations with `auto: true`, each with the `base_sha256` read in the request). Nonexistent destination, the node itself or a descendant: 422.
- **Conflict:** a `base_sha256` different from the current file gives 409 (`conflict.base`); the screen rereads and redoes it.
- **Limits:** up to 10 operations (40 with the children), body up to 64 KB, 20 open changes per project (429). Text that looks like a secret becomes warning `content.secret_suspect`.

## Runner

`python -m server.docs_writer --once` (standard library, `zk` and command-line git only), one process at a time (`flock`). Per job:

1. Job and change match (change `approved`, same job, recalculated `plan_sha256` equal). Otherwise `interno`.
2. Repository: slug in `COCKPIT_DOCS_WRITE_REPOS`, real folder equal to the request's and directly inside `COCKPIT_REPOS_BASE`, `.git` a regular folder, no `index.lock`, merge, rebase or cherry-pick, HEAD on a branch. The repository owner must keep write access on whatever gets created ([Host facts](#host-facts)). Otherwise `repositorio`.
3. **Whole `.docs/` clean** (index equal to HEAD, disk equal to index, no new `.md`): `_index.json` derives from the whole folder and goes in the commit. Comparison by blob hash computed in Python, without `git status`. Otherwise `sujo`. With [extra roots](esquema.md#extra-roots), each one also must be clean (the index derives from them) and a new uncommitted `.docs/zk.json` is refused; but **nothing is written into them**: an operation path only in `.docs/`, and deleting a node whose child lives in the extra root is refused (`delete.read_only`).
4. Revalidates the operations (same function as the API). File changed: `conflito`; zk rule: `validacao`.
5. Writes by folder descriptor (`O_NOFOLLOW` on each part, `O_EXCL` temporary and `rename`), rebuilds `_index.json` and checks the written files again.
6. Commit with low-level commands: `hash-object -w --no-filters`, temporary index from HEAD, `write-tree`, `commit-tree`, check that the commit has exactly these paths, entries for these paths in the real index and `update-ref` with the old value (if HEAD moved, it fails). Hooks (`core.hooksPath=/dev/null`), fsmonitor and repository filters are nullified. Author and committer: the repository's `user.name`/`user.email`. Message `docs(<id>): <op> via cockpit` with reason, change number and who approved. No push.
7. Any failure after writing restores files, created folders and the real index (`git`). Error and log redacted, without content.

Undo later: `git revert <commit>` (the event and the job note say which).

Job closed outside the runner (generic runner marked it abandoned after 2 h, unit killed on timeout): the `approved` change becomes `failed`/`interno` on the next read or runner round, with the content deleted. If it died between writing and moving the ref, `.docs/` stays dirty and the next jobs fail `sujo` until Hil checks (fails closed).

## Host facts

- `/data/git/z-one` and the repositories are `melchior:zdev`, folders `2775` (setgid); `zcockpit` is in `zdev`.
- **`melchior` is in `zdev`**. It matters because what `zcockpit` creates is `zcockpit:zdev`: the runner checks and **refuses** if the repository owner leaves that group.
- The current units have `ProtectSystem=strict` and `/data/git/z-one` read only; only the docs writer gets write access, and only on `.docs` and `.git` (with `hooks`, `config` and `info` still read only).

## How an agent suggests a change

An agent neither proposes nor approves (`POST /api/knowledge/changes` and approval give 403 to an agent token and a borrowed session). It can: read through `GET /api/knowledge*`, check the text with `POST /api/knowledge/validate` and open a `proposta` task (`POST /api/tasks`) with the path, the reason and the suggested text. Hil opens the screen, reviews and proposes.

## Impact on AGENTS.md

Proposed text for the jobs rule (the orchestrator applies it):

> The job allowlist is closed: `run_agent`, `deploy`, `restart_service`, `backup` and `docs_write`. `docs_write` is only born from a request by `hil` with their own local session in docs management (`POST /api/knowledge/changes`), is only approved at `POST /api/knowledge/changes/{id}/approve` (same rule) and only runs in the `z-cockpit-docs-writer` runner: it writes only into `.docs/` of the repositories on the fixed list, validates with zk first, refuses `.docs/` with uncommitted changes, always generates a commit with only those paths and an event, and never pushes. No other path (producer, model, routine, dispatch, generic runner) accepts `docs_write`. Agents only suggest (validate and open a `proposta` task).

## Deviations from the design and pending items

- **Request and approval separated on the server:** the job is born `requested` and is approved separately, like every job. On the screen, the **Salvar** (Save) button does both in sequence, after a confirmation.
- **Move and rename were included** (the design left them out): move keeps the id; renaming an id is an `update` whose result zk validates (children and links must come in the same change).
- **Commit without `git commit --only`:** the low-level commands give the same guarantee (only the paths of the change, nothing already staged goes in) without running repository hooks or filters.
- **Stricter than the design:** refuses `.docs/` with any uncommitted change, not only on the same paths (`_index.json` comes from the whole folder).
- Out of scope: real-time editing, editing `AGENTS.md`, automatic push, a repository without `.docs/INDEX.md`.
