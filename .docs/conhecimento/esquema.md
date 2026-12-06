---
id: cockpit.conhecimento.esquema
title: "Schema: levels, front matter, budgets and validation"
summary: "Formal zk rules: what each level contains, the front matter fields and accepted format, body structure, size budgets and the error and warning codes."
kind: reference
tags: [conhecimento, zk, esquema, validacao]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-28
---

# Schema: levels, front matter, budgets and validation

## Context

Exact reference of what `zk validate` checks. For the why, see [decisoes.md](decisoes.md); for writing well, [escrita.md](escrita.md). The tree comes from the `parent` field (by id), not from folders: the folder is only a convention to group children.

## Levels

| Level | File | `kind` | Rule |
| --- | --- | --- | --- |
| L0 | `AGENTS.md` | (no front matter) | repository rules and a pointer to `.docs/INDEX.md` and the reading guide |
| L1 | `.docs/INDEX.md` | `index` | the root: no `parent`; its `id` is the namespace (`cockpit`) of every id in the repository |
| L2 | area index | `index` | links each child with "when to read"; free path (`cofre.md` or `cofre/INDEX.md`) |
| L3 | node | `guide`, `reference`, `decision`, `runbook`, `plan` | `## Context` first, then sections with one subject each |
| L4 | section | (anchor) | `## ` or `### `; read with `zk show id#âncora` |

Left out of the tree: files and folders starting with `.` or `_` (draft, `_index.json`), folders beyond 4 levels below `.docs/` (or the extra root) and more than 500 files in total.

## Extra roots

A repository with docs outside `.docs/` (cubu_bot has `docs/`, with code links pointing there) declares the folder in `.docs/zk.json`, instead of moving it:

```json
{"extra_roots": ["docs"]}
```

The `.md` files of the extra root join the same corpus (same namespace, `parent`, links and budgets; legacy stays warning only) and `_index.json`, which gains the `extra_roots` key (without it, the index stays byte-for-byte the same). Rules, failing closed (`config.invalid` and **no** extra root read): regular file without symlink, up to 4 KB, UTF-8 JSON without BOM, only the `extra_roots` key (no repeated key, no `NaN`), from 1 to 4 names without repetition; each one is the name of a folder at the repository root (without `/`, `..`, not starting with `.` or `_`; never `.docs` or `.git`), a regular folder (not a symlink) that stays inside the repository. Inside it the same walk defenses apply (symlink, depth, names) and the 500-file limit is the total. **Read only for the cockpit:** management only writes to `.docs/` (see [gestao.md](gestao.md#runner)).

## Front matter

First line `---`, last `---`, up to 24 lines and 2 KB. Only these keys:

| Field | Required | Rule | Example |
| --- | --- | --- | --- |
| `id` | yes | `^[a-z0-9]+([.-][a-z0-9]+)*$`, up to 80; unique; starts with the root id and `.` | `cockpit.cofre.integracao` |
| `title` | yes | up to 120 characters | `"Cofre: integração implementada"` |
| `summary` | yes | up to 200: what it is and when to read it | `"O que está no ar... Leia antes de..."` |
| `kind` | yes | `index`, `guide`, `reference`, `decision`, `runbook`, `plan` | `reference` |
| `tags` | no | list `[a, b]`, up to 8, `^[a-z0-9][a-z0-9-]{0,31}$`, no repetition | `[cofre, reveal]` |
| `parent` | yes, except at the root | an existing id (never a path) | `cockpit.cofre` |
| `status` | yes | `draft`, `stable`, `deprecated` | `stable` |
| `updated` | yes | valid date `AAAA-MM-DD` (YYYY-MM-DD) | `2026-12-06` |

## Accepted format

The parser is our own and minimal (never a generic YAML loader). It accepts only `chave: valor` (key: value) on one line and lists in the `[a, b]` format. A value with `: `, ` #` or tab, or starting with `& * ! | > % @ { } [ ] ' " # , ? : - < = ~` or a backtick, needs quotes (double or single, with no escaping and without the same quote inside). It refuses: anchor and alias (`&a`, `*a`), tags (`!!python/...`), blocks (`|`, `>`), nested maps, multi-line lists, `%YAML`, a key outside the list, a repeated key, control characters and BOM. Everything is text: `2026-12-06` does not become a date.

## Body

- `# Título` (title; warning if missing) and the first `## ` is `## Context` or `## Contexto` (error if not), with up to 1200 bytes (warning).
- Anchors in the GitHub style: lowercase, accents kept, punctuation removed, space becomes `-`, repeated ones get `-1`, `-2`. "Implementação da fase 2 (05/12/2026)" becomes `implementação-da-fase-2-05122026`. Headings inside code blocks do not count.
- Links relative to the file; absolute (`/x`) and leaving the repository (`../../..`) are errors; a nonexistent file or anchor is an error. Links inside code are ignored; `http(s):` is not checked.
- Index with a child without a link in the body: warning.

## Budgets

| What | Limit | Above it |
| --- | --- | --- |
| `index` node (L1, L2) | 4 KB | error: split into areas |
| other nodes (L3) | 12 KB | error: split into children |
| `## ` section | 6 KB | warning: separate subjects |
| `## Context` | 1200 bytes | warning: shorten |
| file read | 256 KB | error `file.too_big`: not even read |

Tokens are estimated by `bytes / 3,5` (conservative for Portuguese). In a legacy doc, budget and links are warning only.

## Codes

| Code | Level | When |
| --- | --- | --- |
| `fm.syntax`, `fm.too_big`, `fm.unknown_key`, `fm.duplicate_key`, `fm.field` | error | front matter outside the rule |
| `fm.missing` | warning | legacy doc without front matter (`--strict` fails it) |
| `id.duplicate`, `id.namespace` | error | repeated id (the first by path stays) or outside the root |
| `parent.missing`, `parent.cycle` | error | nonexistent parent, legacy or cycle |
| `root.missing`, `root.parent`, `root.kind` | error | root absent or wrong |
| `doc.context` / `doc.h1` | error / warning | Context missing / title missing |
| `budget.doc` | error (warning on legacy) | above budget |
| `budget.section`, `budget.context`, `index.unlinked_child` | warning | see above |
| `link.outside`, `link.broken`, `link.anchor` | error (warning on legacy) | invalid link |
| `file.too_big`, `file.encoding`, `file.symlink_outside` | error | file refused |
| `config.invalid` | error | `.docs/zk.json` outside the rule: no extra root is read |
| `file.name`, `walk.depth`, `walk.symlink_dir` | warning | ignored in the walk |
| `walk.limit` | error | more than 500 files |
| `index.stale` | error | `_index.json` missing or stale (`--no-index` skips it) |
