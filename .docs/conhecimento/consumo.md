---
id: cockpit.conhecimento.consumo
title: "Reading guide: how to read only what you need"
summary: "How an agent finds and reads just the part it needs: start at L1, go down by summary and tags, read the section map first, prefer the section. zk CLI, jq and API."
kind: guide
tags: [conhecimento, agentes, zk, consumo]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-28
---

# Reading guide: how to read only what you need

## Context

Read this before opening any doc in `.docs/`. Golden rule: **never load the whole folder**; go down one level at a time, and only when the `summary` or the `tags` say the subject is there. Steps in [Step by step](#step-by-step); commands in [CLI](#offline-cli); without the CLI, [jq and grep](#without-the-cli-jq-and-grep); through the cockpit, [API](#through-the-cockpit-api).

## Step by step

1. **Map (L1):** `zk tree --summary` (or open `.docs/INDEX.md`). Choose the area by its "when to read".
2. **Candidates:** `zk find --q <termos>` (also searches the body and already points to the section) or `zk find --tag <tag>`. The output already includes tokens.
3. **Node map before the node:** `zk show <id> --toc` lists the sections with tokens and one line each.
4. **Read the minimum:** `zk show <id>#<âncora>`. Read the whole doc only if it is small (up to about 3 thousand tokens) and you need all of it.
5. **Stop** when you have what you need. Cite `id#âncora` in the report or in the commit, not the whole file.

Legacy doc (no front matter, like `api.md` at 64 KB): always `--toc` first and `--section` after; it shows up in `zk find --legacy` and at the end of `zk tree --legacy`.

## 3-command recipe (use instead of grep)

```sh
zk find --q <terms>                   # 1. the right node and section, with tokens and a snippet
zk show <id> --toc                    # 2. the node map (only if needed)
zk show <id> --section <anchor>       # 3. just the section
```

`grep -r` over `.docs/` costs **7 to 12 thousand tokens per question** (measured on a test bench); `zk find` costs **less than 1.5 thousand** (output of ~1,500 characters at most). Real example (the content is in the body, not in the title):

```
$ zk find --q "routine heartbeat"
cockpit.modelo-dados.rotinas-alertas  ~1.6k tk  [reference] Data model: routines, alerts, channels and deliveries
  ...
cockpit.agendamento.nucleo  ~2.6k tk  [reference] Routines: how the clock and the gate behave
  cockpit.agendamento.nucleo#rules-in-force  ~1.4k tk  `retry_delays_min`; per routine, `max_retries` from 0 to 3 ...
cockpit.agendamento.operacao  ~2.6k tk  [reference] Routines: execution, failures, resources and phases
(... more nodes; the real output is ~1.4 thousand characters)
```

→ `zk show cockpit.agendamento.operacao --section resources-and-performance` (~0.4k tokens). Search rules: all terms must appear in the node; if no node has all of them, the list comes with the line `(correspondência parcial: nenhum nó tem todos os termos)` (partial match: no node has all terms); 1-letter words are ignored and the query is cut at 12 terms / 200 characters. No result: `zk tree --depth 2` and alternative terms (synonym, singular, stem).

## How to get zk (for people and agents)

| Where you are | Command |
| --- | --- |
| at the root of z-cockpit, z-vault or cubu_bot (clone or container included) | `python3 zk <ação>` |
| in any folder of the server, any user | `zk <ação>` (uses the `.docs/` of the repository you are in) |
| without the repository, only with the cockpit | `GET /api/knowledge/search?q=` and `GET /api/knowledge/doc/<id>` |

It needs only Python 3; it installs nothing and does not use the network.

**Adopting it in a new project:** 1) copy the `zk` file to the root; 2) create `.docs/INDEX.md` with the front matter from [esquema.md](esquema.md); 3) `python3 zk build && python3 zk validate`; 4) put the notice "use `python3 zk find` before searching" in `AGENTS.md`; 5) add the destination in z-cockpit's `deploy/zk-sync.py`.

## Offline CLI

Standard library only, no network; runs in any repository with `.docs/` (the root is found by walking up from the current folder, or `--root`).

```sh
ZK="python3 zk"                             # at the root of any repository; on the server this also works: zk
$ZK tree --summary                         # tree with summary and tokens
$ZK tree --from cockpit.agendamento --depth 1
$ZK find --tag cofre                       # filters by tag (repeat --tag for AND)
$ZK find --q "reveal prod"                 # terms (AND), accent- and case-insensitive; finds node and section, in the body too
$ZK find --q heartbeat --limit 20          # more nodes (default 8, cap 50); --json for machines
$ZK show cockpit.cofre.integracao --toc    # section map with tokens
$ZK show cockpit.cofre.integracao#reveal   # just the section
$ZK show api.md --section erros            # legacy doc by path
$ZK show cockpit.cofre --meta              # metadata in JSON (bytes, tokens, children)
$ZK --root ../z-vault tree                 # another repository
```

## Without the CLI: jq and grep

`.docs/_index.json` is generated from the front matter (one field per line, short lines, so that `grep -r` does not dump whole nodes) and versioned together with the docs.

```sh
jq -r '.docs[] | "\(.id)\t\(.tokens)\t\(.summary)"' .docs/_index.json   # catalog
jq '.tags.cofre' .docs/_index.json                                         # ids by tag
jq -r '.docs[] | select(.id=="cockpit.cofre.integracao") | .sections[] | "\(.anchor)\t\(.tokens)\t\(.summary)"' .docs/_index.json
grep '"id": "cockpit.agendamento' .docs/_index.json                        # only the short id line; use jq for the node
```

To read a section without the CLI: `grep -n '^## ' arquivo.md` and then `sed -n 'início,fimp' arquivo.md`.

## Through the cockpit API

Read only, always with `bytes` and `tokens`; contract in [api.md](../api.md) (knowledge section).

```
GET /cockpit/api/knowledge/tree?project=z-cockpit&depth=1
GET /cockpit/api/knowledge/search?q=reveal&tag=cofre&project=z-cockpit
GET /cockpit/api/knowledge/doc/cockpit.cofre.integracao?project=z-cockpit&toc=1
GET /cockpit/api/knowledge/doc/cockpit.cofre.integracao?project=z-cockpit&section=reveal
GET /cockpit/api/knowledge/doc?project=z-cockpit&path=.docs/api.md&toc=1
```

## Example

Task: "change the vault reveal rule".

1. `zk tree --depth 1` (~0.1k tokens): the `cockpit.cofre` area is the one for secrets.
2. `zk find --q reveal`: points to `cockpit.cofre.integracao#reveal` with ~0.4k tokens.
3. `zk show cockpit.cofre.integracao --toc` (~0.3k tokens): confirms that the rest of the node is not needed.
4. `zk show cockpit.cofre.integracao#reveal`: only that was read.

Before: the whole `cofre.md` (14 KB, ~4k tokens). After: ~1k tokens in total, counting the maps.
