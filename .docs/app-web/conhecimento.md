---
id: cockpit.web.conhecimento
title: "Web app: Knowledge screen (leveled docs)"
summary: "Screen #/conhecimento: leveled tree, search, reader, safe Markdown and doc management (create, edit, move, delete; local hil only). Read when touching kn-ui, kn-edit or the route."
kind: reference
tags: [web, app, conhecimento, docs]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: Knowledge screen (leveled docs)

## Context

`#/conhecimento` browses `.docs/` the same way `zk` does (guide in [consumo.md](../conhecimento/consumo.md)): root, areas, nodes, one section at a time. Reading is open and needs no login. Create, edit, move and delete are enabled only with the local session of `hil` and save with a single **Salvar** (Save) button ([doc management](#doc-management); design in [gestao.md](../conhecimento/gestao.md)). API contract in [conhecimento.md](../api/conhecimento.md). Tabs: **Documentos** (Documents, this one), `incidentes` and `eventos` (unchanged).

## Routes and deep link

| Hash | Shows |
| --- | --- |
| `#/conhecimento` | project tree (default `z-cockpit`), search and **Como consumir** (How to consume) |
| `#/conhecimento/<id>` | the node: Context block (or the first level 2 one if there is none) |
| `#/conhecimento/<id>?secao=<âncora>` | only that section (`?section=` of the API) |
| `#/conhecimento/<id>?inteiro=1` | whole document (the button shows the tokens first) |
| `#/conhecimento?caminho=.docs/api.md` | legacy doc or one outside the tree, by path |
| `...?projeto=<slug>` | another project (the selector uses this) |

`lib/router.js` validates everything and discards what is invalid: id outside `^[a-z0-9]+([.-][a-z0-9]+)*$` (80), section outside letters, digits, `_` and `-`, absolute path, with `..`, `//` or not ending in `.md`. It goes into `route.params` (`projeto`, `secao`, `caminho`, `inteiro`); only this screen has `params`.

## What the screen does

- **List** (`GET knowledge/tree`, one call with `depth=0` only for the selector): readable at a glance. Row = title, `draft`/`deprecated`, validator warnings, how many children and a two-line summary; areas (level 1) highlighted. Type, tokens, path, tags, move and delete are in the row's `⋯`; order, totals and **Como consumir** in the top `⋯`. Collapsible `<details>`: the root opens, the parents of the open node too, the rest stays as the user left it (`sessionStorage`).
- **Transition** (`lib/kn-nav.js`): changing section or document does not reload the screen. The text fades out, the loader sits in the middle and the new text appears; the bar and the menu stay. Each step lasts half of `--z-dur-fast` (zero with reduced motion). The view exposes `leaveForNavigation`, which `app.js` respects.
- **Where to start now** (`lib/kn-start.js`, `GET tasks?project=`): at the top of the list, what is waiting for Hil, what is in progress and the next one. The task body can carry `Próximo passo:` (next step), `Vez de: Hil|agente` (whose turn) and `Doc: <id>`; a proposal always counts as waiting for Hil.
- **Search** (`GET knowledge/search`): text; tags are under **⋯ filtrar por tag** (filter by tag) (`aria-pressed`), 300 ms wait, a stale response never overwrites the new one.
- **Document window**: full screen layer over the list. Fixed bar (title, **Editar** (Edit), **Fechar** (Close), `⋯`), sections in a horizontal menu (`Tudo` = whole) and only the text scrolls. Closing returns to the list with filter, expansion and scroll. Without the hil session, **Editar** is disabled.
- **Errors**: reads with `redirectOn401: false` (401/403 are not expected and become a message, without login). A node 404 shows "Nó não encontrado" (Node not found) with the tree beside it; a project without docs shows the empty state with step-by-step instructions.

## Doc management

**Who can.** `auth/me` goes into `loadDocs`. `docsAccess` (`lib/kn-edit.js`) only allows it with `kind: human`, `is_owner`, mode and via `local`. Without that (stub, no session, another human, agent, or `auth/me` that did not answer) the buttons stay disabled with the notice `mcmds cockpit-senha`. Late 401/403 (propose, approve, validate) disable the form immediately, with the same notice (`redirectOn401: false` on everything).

**While editing.** Menu with the `##` headings of the text (clicking jumps to the line). Text typed and not sent is not lost when using "voltar" (back) or links: the editor stays on top until **Fechar** (which asks); closing or reloading the tab also asks.

**Salvar.** One confirmation (summary of what changes); the screen makes the request (`POST /changes`) and then the approval. The reason is optional (default "edição pela tela", edited from the screen). If the approval fails, the request stays open with **Aprovar e gravar** (Approve and write) and **Rejeitar** (Reject).

**Buttons.** In the reader: **Editar**, **Mover ou renomear** (Move or rename), **Excluir** (Delete) and **Novo filho deste documento** (New child of this document); in the tree: **Novo documento** (New document). The root (`.docs/INDEX.md`) has neither **Mover** (Move) nor **Excluir**; a legacy doc (without front matter) does not open the editor, because the server does not write legacy docs.

**Editor** (`lib/kn-edit-ui.js`, `openWorkbench`): monospaced `<textarea>`, no library. The text lives only in memory (never in `localStorage` or in the URL) and the editor node is reused on each screen update; changing node discards it.

| Part | What it does |
| --- | --- |
| Load | `GET knowledge/doc/{id}` returns the body **without** front matter: the file is rebuilt from the fields (`composeFile`) and the `sha256` becomes the `base_sha256` |
| Live validation | 600 ms after the last keystroke, `POST knowledge/validate`; a stale response is discarded (counter) and editing invalidates the accepted response. Local errors (schema, Context, 16 KB, budget) never reach the server |
| Problems | level, code, `arquivo:linha` (file:line); clicking moves the cursor. A `link.*` problem in another file gets **Editar este arquivo nesta mudança** (Edit this file in this change) (searches by path and adds an `update` to the same change) |
| Meter | bytes, tokens (`bytes / 3,5`) and level budget (index 4 KB, node 12 KB, file 16 KB); only "ok" or "crítico" (critical), no made-up threshold bands |
| Guided creation | title, parent (tree selector), suggested id `<pai>.<slug>`, type, tags (suggestions from those already used), summary and path (`.docs/<pasta-do-pai>/<slug>.md`). Template with `status: draft`, `updated` set to today and Context + sections. Once the text is touched, the fields stop rewriting it (**Refazer o modelo** (Rebuild the template) asks first) |
| Link in parent | opens the parent in the same change and appends `- [título](rel): resumo` |
| Preview | `lib/md.js` (safe), without the front matter |
| Guide | the 4 tips from [escrita.md](../conhecimento/escrita.md) on the side and the notice that agents do not write: they only suggest through a `proposta` task |

**Move:** the id stays; the new path is validated; option to change the text along with it (relative links inside the file). The notice says that whoever links to the old path must change in the same change; the server error appears in the list and leads to the file. **Delete:** asks for the id to be typed; a node with children requires choosing `reparent_children_to` (the selector excludes the node itself and its descendants); never the root.

**When Salvar is enabled.** No local or server error **for this text** and no blocker (typed id, destination of the children); a filled-in reason must have 3 to 200 characters. No write route runs without the confirmation.

**State.** `lib/kn-edit.js` `createTracker` queries `GET knowledge/changes/{id}` (2 s, 3 s, 5 s, 8 s...; stops at the final state or after 8 queries; **Verificar de novo** (Check again) restarts; injectable timers). States: proposed (approval pending), approved (waiting for the runner), rejected, expired, written, failed. The `z-cockpit-docs-writer` runner may not be installed: with the change `approved` and the job `requested`/`approved`, the card says "Aguardando o executor" (Waiting for the runner) and points to `deploy/README.md` (runner section). **Only `applied` with `commit` counts as written**; `applied` without commit calls for checking. **Mudanças recentes** (Recent changes) (`GET knowledge/changes?project=&limit=20`, loaded on open) shows state, commit and `result_code`/`error`; an old proposal can still be approved or rejected there.

**Errors** (`mapChangeError`): 409 `conflict.base` reloads the new version and keeps the user's text in a read-only box (copy, or **Usar o meu texto sobre a versão nova** (Use my text over the new version) with the new hash); 409 from a rule shows the problems; 410, 413 (never reads the body, which may be proxy HTML), 429 and per-field 422 (the reason appears next to the field) in Portuguese. API text is always text.

## Safe Markdown

`lib/md.js` is our own and only builds nodes with `h()`: raw HTML, `<script>` and `onerror` appear as text, an image becomes `[imagem: alt]`, there is never `innerHTML`. Links go through `resolveDocLink` (`lib/kn-data.js`): `http(s)` opens with `rel="noopener noreferrer nofollow"`; any other scheme (`javascript:`, `data:`, `vbscript:`, `file:`), `//host`, absolute path, `..` that leaves the project and a file that is not `.md` become text. A node id and a relative `.md` (resolved against the open file) become `#/conhecimento/<id>`. Limits: 300 thousand characters, 6 thousand lines, table with up to 200 rows and 12 columns, 6 nesting levels.

## Code and tests

| File | Role |
| --- | --- |
| `views/conhecimento.js` | load (`loadDocs`), tabs, `docsTab` |
| `lib/kn-data.js` | pure: tokens, branch, order, tree index, tags, links, API paths, `loadDoc` |
| `lib/kn-ui.js` | tree, search, reader, **Como consumir** |
| `lib/md.js` | Markdown renderer |
| `lib/kn-edit.js` | pure: bodies of the 4 operations, front matter, local validation, slug, id and path, access, errors, states, `createTracker` |
| `lib/kn-edit-ui.js` | buttons, editor (`openWorkbench`), change card, **Mudanças recentes** |

Tests in `test/md.test.js`, `kn-data.test.js`, `kn-ui.test.js`, `kn-edit.test.js`, `kn-edit-ui.test.js`, `conhecimento-view.test.js` and `router.test.js` (attacks and hostile text included).

## API gaps

- `GET /doc` serves the body **without** the front matter and with no raw version: the editor rebuilds the file from the fields (id, title, summary, kind, tags, parent, status, updated), so the rebuild may differ in whitespace and quotes from the real file (the `base_sha256` is that of the real file). `raw=1` or a field with the exact text is missing.
- There is no way to know whether the runner is installed; the screen only sees the stalled job.
- The format of `ops` inside `GET /changes` is not described; the screen assumes `op`, `path`, `bytes` and `tokens`. Validate does not return the previous tokens (the screen uses those from `GET /doc` and from the tree).
- Renaming an id has no operation of its own (it is an `update` with children and links in the same change).

- The tree does not carry `parent` per node (the app infers it from the nesting).
- No search filter by `kind` and `status` on the screen (the API accepts it; an interface decision is missing).
- Search runs on the collector's 1 h index: a new doc appears only after it.
