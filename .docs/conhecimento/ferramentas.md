---
id: cockpit.conhecimento.ferramentas
title: "Tools: zk CLI, index, collector, routes and database"
summary: "Where the zk code lives, the CLI commands and exit codes, the _index.json format, what the knowledge collector writes, the read routes and the tables."
kind: reference
tags: [conhecimento, zk, cli, api, coletor]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-28
---

# Tools: zk CLI, index, collector, routes and database

## Context

The pieces that read the organization described in [esquema.md](esquema.md). A single library (`zk/`), used by the offline CLI and by the cockpit collector, guarantees that the rule is the same on both sides. How to use it day to day: [consumo.md](consumo.md).

## Where the code lives

`zk/` at the z-cockpit root (`core.py`: front matter, sections, walk, validation, index, search; `cli.py`: commands). Standard library only, no network and without importing anything from `server/`. The API and the collector import `zk`: the code copy to `/opt/z-cockpit/app` (today manual, per folder) **must include `zk/`** (see `deploy/README.md`). Other repositories use it by path, without copying anything:

```sh
python3 /data/git/z-one/z-cockpit/zk --root /data/git/z-one/z-vault validate
PYTHONPATH=/data/git/z-one/z-cockpit python3 -m zk tree
```

When z-vault and cubu_bot adopt it, the package may become its own repository (`z-knowledge`), with the cockpit pinning the version. Tests: `tests/blue/test_zk_blue.py`, `tests/red/test_zk_attack.py`, `tests/blue/test_zk_find_blue.py` and `tests/red/test_zk_find_attack.py` (search).

## CLI

| Command | Does | Exit |
| --- | --- | --- |
| `build [--check]` | writes `.docs/_index.json` (atomic; refuses a symlink destination); `--check` only compares | 1 if there is a validation error, if `--check` finds a difference or if it cannot write |
| `validate [--strict] [--json] [--no-index]` | all schema rules and the up-to-date index | 1 on error (with `--strict`, also on warning) |
| `tree [--from ID] [--depth N] [--summary] [--legacy]` | tree with kind, status (if not `stable`) and tokens | 1 without a root |
| `find [--tag T]... [--q TERMOS] [--kind K] [--status S] [--limit N] [--legacy] [--json]` | searches **terms** (words of 2+ letters, accent- and case-insensitive; all must appear in the node, otherwise it repeats with any of them and warns `correspondência parcial`, partial match) in title, id, tags, summary, section titles **and body**, weighted (title and tags > summary and titles > body). Shows up to 8 nodes (`--limit`, cap 50) and, per node, up to 3 sections with `id#âncora`, tokens and a snippet of up to 100 characters. Query of up to 12 terms and 200 characters. `--sections` is accepted, but no longer needed | 1 with no result (the message suggests `zk tree --depth 2`) |
| `show REF [--section A] [--toc] [--meta]` | whole node (without the front matter), one section, the map or the metadata; `REF` = id, `id#âncora`, `.docs/x.md` or `x.md` | 1 if not found (the message lists the 3 most similar ids) |

With `.docs/zk.json` ([extra roots](esquema.md#extra-roots)), all commands also see the `.md` files of the extra root (`show docs/x.md` by path). `--root` works before or after the command; without it, the root is the first folder upward with `.docs/`. Without `.docs/`: exit 2. `show` only queries what the walk read: it never opens a path that came from the argument.

`find` reads only the text the walk has already loaded (does not open a file, does not follow a symlink), strips control characters from the query and the output and never executes anything from the content. `--json` keeps the usual fields and adds `score` (node and section) and `snippet` (section); without `--limit`, the JSON brings all nodes. Ranking: sum of the weights per term; a tie goes to the node with fewer tokens. Inside the node, the section with the whole phrase or with more terms comes first. Without `--limit`, the text output is trimmed to fit in ~1.5 thousand characters (nodes beyond the first lose sections).

## The `_index.json` index

Generated from the front matter of valid nodes (legacy docs are left out), deterministic (no date), valid JSON with **one field per line** (1 space of indentation per level) and short lines, so that `grep -r` prints only the matching line and does not dump whole nodes (measured on 2026-12-06: the longest line had 13,140 characters). Short lists (`tags`, `children`) stay on one line; a list that exceeds ~200 characters becomes one item per line; each section of the node takes its own line (`{"anchor": ..., "title": ..., "level": 2, "tokens": N, "summary": ...}`), which only opens into fields if it does not fit. Same keys, values and order as before; only two things are cut, deterministically: a **section title over 80 characters** becomes the first 79 + `…` (an anchor above 120, which `zk show` already refuses, likewise), and any text exceeding 214 characters after escaping (the 200-character `summary` fits whole) is cut with `…`. Cap: no line exceeds ~240 characters.

```json
{
 "format": "zk-index/1",
 "generator": "zk 0.1.0",
 "root": "cockpit",
 "count": 18,
 "tags": {
  "cofre": ["cockpit.cofre", ...]
 },
 "docs": [
  {
   "id": "cockpit.cofre",
   "title": "...",
   "tags": ["cofre", "mapa"],
   "children": ["cockpit.cofre.integracao", "cockpit.cofre.desenho"],
   "sections": [
    {"anchor": "contexto", "title": "Contexto", "level": 2, "tokens": 160, "summary": "..."},
    ...
   ]
  },
  ...
 ]
}
```

`children` follows the order of the links in the parent. Versioned together with the docs; `zk validate` reports `index.stale` if it fell behind. The collector never reads this file (it rereads the front matter).

## `knowledge` collector

Every 1 h, per project with a path: `.docs/` is now **recursive** (same walk as zk); ADRs and runbooks stay as before. For each file in `.docs/`: title (from the front matter or from `# `), `doc_id`, `doc_kind`, `summary`, `tags`, `parent`, `status`, `updated`, tokens, sha256, position among siblings and the `zk validate` problems of that file (up to 10). The section map (`##` and `###`: anchor, title, bytes, tokens) goes to `knowledge_sections`. **The body is never stored.** Title, summary, section titles and messages go through `redact`; if the title changes in redaction, the stored anchor comes from the redacted title. Ids that move files between collections do not break the unique index. A project with a knowledge error gets a warning in the collector run. If the zk read or the listing of `.docs/` fails, the `.docs/` index from the previous collection stays intact (ids and sections). Extra roots from `.docs/zk.json` enter as `doc` (`zk.walk_all` walk), except `docs/adr/` and `docs/runbooks/`, which stay `adr` and `runbook`; without the configuration, their rows leave in the next collection. The library separates `zk.walk` (only `.docs/`, used by the runner to find a new file) from `zk.walk_all` (`.docs/` and extra roots).

## Read routes

Full contract in [api.md](../api.md); summary:

| Route | Source | Returns |
| --- | --- | --- |
| `GET /api/knowledge` | database | the old list, with the new fields (`doc_id`, `doc_kind`, `summary`, `tags`, `parent`, `status`, `updated`, `tokens`) |
| `GET /api/knowledge/tree?project=&depth=` | database | tree per project, orphans and legacy, with tokens |
| `GET /api/knowledge/search?q=&tag=&project=&kind=&status=&limit=` | database | matching nodes and sections, with tokens |
| `GET /api/knowledge/doc/{id}?project=&section=&toc=` | file | whole node, section or just the map |
| `GET /api/knowledge/doc?project=&path=&section=&toc=` | file | the same by indexed path |

Management (phase 2): `POST /api/knowledge/validate`, `POST|GET /api/knowledge/changes` and `approve|reject`, writing by the `docs_write` runner ([gestao.md](gestao.md)); `zk.overlay` validates the proposed corpus without writing.

On the `doc` routes, `writable` says whether management can write the file (`false` outside `.docs/`, in the extra root: the screen disables the buttons and shows "Somente leitura", Read only); `kind` is the front matter one and `source` is the origin (`adr`, `doc`, `runbook`); on the old list, `kind` is still the origin and the front matter one comes in `doc_kind`.

## Database

`knowledge_docs` gained `doc_id`, `doc_kind`, `summary`, `tags_json`, `parent_id`, `status`, `updated`, `tokens`, `sha256`, `issues_json`, `child_order` (per-column migration, idempotent) and the partial unique index `(project_id, doc_id) WHERE doc_id IS NOT NULL`. New table `knowledge_sections` (deletes in cascade with the doc) and, in management, `knowledge_changes`. Detail in [modelo-dados.md](../modelo-dados.md).

## zk distribution

The source is `zk/` in z-cockpit. The other copies are generated and must be identical: the single `zk` file in z-vault and in cubu_bot, `/usr/local/bin/zk` and the deployed copy in `/opt/z-cockpit/app/zk` (used by the docs runner).

```sh
python3 deploy/zk-sync.py            # checks all (exits 1 if any fell behind)
python3 deploy/zk-sync.py --apply    # updates the copies in the other repositories (then: commit there)
sudo python3 deploy/zk-sync.py --host  # also the server command and the deployed copy
```

**Changed something in `zk/`? Run all three.** On 2026-12-07 an old deployed copy rewrote the index in the old format.
