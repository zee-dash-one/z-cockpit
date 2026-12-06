---
id: cockpit.conhecimento.escrita
title: "Writing guide: a good node"
summary: "How to write or convert a doc: keep the big idea, solve point by point, with examples, progressively. Checklist, Context, ids and tags, when to split, before and after."
kind: guide
tags: [conhecimento, agentes, escrita, docs]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-28
---

# Writing guide: a good node

## Context

Applies to every agent that helps Hil build this documentation. Hil's principle: **keep the big idea, solve point by point, with examples, progressively**. This node brings the principle applied, the checklist, the Context template, the rule for ids and tags, when to split, a real before and after, and the workflow. Formal rules (fields, limits, error codes) in [esquema.md](esquema.md).

## The principle, applied

1. **Big idea:** each node starts by saying what it is for and where each detail is. Whoever reads only the Context already knows whether to continue.
2. **Point by point:** one section, one subject. If the section covers two things, make two sections; if the node covers two areas, make two nodes.
3. **With examples:** every rule that changes behavior brings a concrete case (command, payload, table, before and after).
4. **Progressive:** from general to detail. The parent summarizes and points; the child details. Never repeat the detail in the parent.

## Checklist for a good node

- [ ] Complete and valid front matter (`zk validate` with no errors).
- [ ] `summary` answers "what it is and when to read it" in up to 200 characters.
- [ ] `# Título` (title) equal or close to `title`; the first `## ` is `## Context` (`## Contexto` in repositories documented in Portuguese; `zk` accepts both).
- [ ] Context with 3 to 6 lines: what it is, state, when to read, where each detail is (links).
- [ ] Short sections (up to 6 KB) with titles that work as anchors (`#reveal`, `#rotação`).
- [ ] Separates **verified**, **decision** and **pending** (rule 6 of `AGENTS.md`).
- [ ] Relative links that exist (`zk validate` checks file and anchor).
- [ ] An index (`kind: index`) links all children, in reading order, with "when to read".
- [ ] Within budget: index up to 4 KB, node up to 12 KB.
- [ ] `updated` with the date of the change; `_index.json` regenerated in the same commit.

## How to write the Context

Template (replace what is between `<>`):

```markdown
## Context

<What it is, in one sentence>. <State: live since X / proposal / phase 2>. <When to read: when touching Y>.
<Where each detail is: [regras](#regras), [falhas](#falhas), child [z](z.md)>.
```

Real example (`cockpit.cofre`): "Vault for project credentials (dev, staging and prod), separate from CUBU's login vault. [...] Live since 2026-12-05. The cockpit keeps only metadata." No history, no long justification: that goes in the sections or in a `decision` node.

## Ids and tags

- **id** = `<raiz>.<área>[.<assunto>]` (root.area[.subject]), lowercase, digits, `.` and `-`: `cockpit.cofre.integracao`. The repository root is the id of `.docs/INDEX.md` (`cockpit`, `vault`, `cubu-bot`).
- The id is **stable**: moving the file or changing the title does not change the id. Rename an id only with a search and replace of every `parent` and link that cites it.
- **tags**: up to 8, lowercase without accents (`seguranca`, not `segurança`), nouns of the subject (`cofre`, `alertas`, `api`). Use `mapa` in indexes. Reuse tags that already exist (`jq '.tags | keys' .docs/_index.json`).

| Good | Bad | Why |
| --- | --- | --- |
| `cockpit.agendamento.fase2` | `cockpit.Fase2-Alertas` | uppercase |
| `cockpit.seguranca.auth` | `cockpit/seguranca/auth` | a path is not an id |
| `tags: [cofre, reveal]` | `tags: [Cofre, revelação de segredo]` | uppercase, space, accent |

## When to split

Split when `zk validate` reports `budget.doc` (node above 12 KB, index above 4 KB) or when the node covers areas that are read at different times. How:

1. The old file **stays at the same path** and becomes the area index (`kind: index`): links from outside (including from `AGENTS.md`) do not break.
2. The children go to a folder with the same name: `cofre.md` and `cofre/integracao.md`, `cofre/desenho.md`.
3. **Move the text, do not rewrite it.** Add only front matter, Context and, if needed, a `## ` to separate subjects. Fix the relative links (`api.md` becomes `../api.md`).
4. An anchor cited from outside that moved to another file: fix the link of whoever cites it (`zk validate` shows `link.anchor`).

## Before and after (real example)

**Before** (`cofre.md`, 14 KB, ~4k tokens): one page with note, integration, boundary, component, model, policy, health and reveal; whoever wanted only the reveal loaded everything.

**After:** index with Context and map (2 KB) plus two children.

```markdown
---
id: cockpit.cofre.integracao
title: "Cofre: integração implementada (fase 3 do zvault)"
summary: "O que está no ar desde 05/12/2026: cliente do broker, token, coletor vault, espelho de metadados, estados, reveal e pendências. Leia antes de mexer em segredos no cockpit."
kind: reference
tags: [cofre, segredos, zvault, reveal]
parent: cockpit.cofre
status: stable
updated: 2026-12-06
---
```

The same was done with `agendamento.md` (37 KB): index plus six children (design, rules and alerts, operation, phase 1, phase 2, gaps).

## Workflow

```sh
ZK="python3 /data/git/z-one/z-cockpit/zk"
$ZK validate --no-index     # during editing: errors and warnings
$ZK build                   # regenerates .docs/_index.json
$ZK validate                # before the commit: includes the up-to-date index
git add .docs/<arquivos> .docs/_index.json
```

Converting a legacy doc: choose the area in `INDEX.md`, apply this guide, remove its row from the "A converter" (To convert) table and put it in the areas table (or in the area index).
