---
id: cockpit.conhecimento.decisoes
title: "Tiered knowledge decisions (2026-12-06)"
summary: "Why versioned files, a tree by parent, own parser, versioned index, code in the cockpit, the doc route reading the file; and where the design deviated from the request."
kind: decision
tags: [conhecimento, decisao, zk]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-29
---

# Tiered knowledge decisions (2026-12-06)

## Context

Decisions taken while designing and implementing the base (Hil can change any of them). Those that came ready from the orchestrator are marked; the others are refinements from this stage. Deviations from the request in [Deviations](#deviations).

## Decisions

1. **Source of truth = versioned Markdown** in each repository's `.docs/` (orchestrator). Readable offline by any agent; the cockpit database is a derivable cache. The glossary now says so.
2. **Tree by `parent` (id), not by folder.** Moving a file does not break the tree and the id stays stable. The folder is a convention (`cofre.md` + `cofre/`).
3. **Namespace = root id.** Every id starts with the id of `.docs/INDEX.md` (`cockpit.`); z-vault and cubu_bot will have their own, and ids do not collide across projects.
4. **Own minimal parser.** Only `chave: valor` (key: value) and `[a, b]`; no generic YAML (no `yaml.load`, no tags, anchors or blocks). A value that YAML would read differently requires quotes, so another YAML reader sees the same thing.
5. **`## Context` mandatory** as the first section (`## Contexto` in repositories documented in Portuguese; `zk` accepts both): it is the "context in the file" of the request and what the agent reads to decide whether to go deeper.
6. **Budget is an error on a node and a warning on legacy.** Converting means fitting; legacy does not break the suite while it is not converted.
7. **`_index.json` versioned, only with valid nodes and without a date.** An agent without the CLI uses `jq`/`grep`; an edited legacy doc does not make the index stale. Freshness is enforced by `zk validate`, not by a suite test (another agent editing a doc must not turn the suite red).
8. **Code in `zk/` inside z-cockpit** (the orchestrator asked for the choice). Deploy only copies the cockpit, and the collector needs the same rule as the CLI; `z-skills` is a collection of bot skills and `packages/` is out of this stage. The CLI runs by path in any repository; extract it to its own repository when the second project adopts it.
9. **The `doc` route reads the file on request; the database keeps only metadata and the section map.** This keeps the rule "the content is never stored" (and its test) and avoids a secret copied into the database. Defenses: the path comes only from the index row, it is refused if absolute, with `..` or outside the project after resolution; regular file, up to 256 KB, UTF-8; a re-read id different from the request gives 409. Not verified in production: the HTTP unit has `ProtectSystem=strict` (reading allowed) and `zcockpit` is in `zdev`.
10. **Tokens = bytes / 3.5**, rounded up: conservative estimate for Portuguese.
11. **Names in the API:** on the new routes `kind` is the front matter one and `source` is the origin; on the old list `kind` is still the origin (the current screen depends on it) and the front matter one comes in `doc_kind`.
12. **Sections stored only with the redacted title**; if redaction changes the title, the stored anchor comes from the redacted title (no secret in the database, not even in lowercase).
13. **Extra roots by configuration, read only** (2026-12-06, when converting cubu_bot): cubu_bot's `docs/` is cited by code and by other agents' files; moving it to `.docs/` would break links that cannot be fixed now. `.docs/zk.json` declares the folder; fails closed; management still writes only to `.docs/` and the screen warns "Somente leitura" (Read only). Tests: `tests/blue/test_zk_extra_roots_blue.py`, `tests/red/test_zk_extra_roots_attack.py`. Rules in [esquema.md](esquema.md#extra-roots).
14. **Short-line `_index.json`** (2026-12-06): in a test bench, simple agents ran `grep -rn <termo> .` and the line of a whole node (up to 13,140 characters) entered the output, ~9 thousand tokens in one question. `grep` cannot be prevented, so the index became one field per line, sections one per line, short lists on one line, and no line exceeds ~240 characters. The JSON is still valid with the same logical content; a section title above 80 characters is truncated with `…` (deterministic). `build --check` and `validate` compare with the new rendering, so an index in the old format shows up as stale until a `zk build`. Tests: `tests/blue/test_zk_index_lines_blue.py`, `tests/red/test_zk_index_lines_attack.py`. Format in [ferramentas.md](ferramentas.md#the-_indexjson-index).

## Deviations

- **L2 at the old path:** the pilots became an index in the file itself (`cofre.md`, `agendamento.md`) with children in `cofre/` and `agendamento/`, instead of `<área>/INDEX.md`. Reason: `AGENTS.md` (which this stage cannot change), the screen and other docs link to these paths. A new area may use `<área>/INDEX.md`.
- **Pilots split:** `cofre.md` (14 KB) and `agendamento.md` (37 KB) exceeded the 12 KB budget; they became index plus children, with the text moved and not rewritten. The link from `api.md` to the phase 2 anchor was fixed.
- **`.docs/README.md` stayed** (it is the reading order of `AGENTS.md`) and points to `INDEX.md`.
- **CLI name:** `zk` (z-knowledge), short to type.
