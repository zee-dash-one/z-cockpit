---
id: cockpit.api.conhecimento
title: "API: conhecimento (árvore, busca, documentos e gestão)"
summary: "Índice, árvore, busca e leitura por seção (`/api/knowledge*`) e a gestão dos docs (validar, propor, aprovar). Leia ao consumir a base pela API ou ao montar a tela de edição."
kind: reference
tags: [api, conhecimento, docs, busca]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: conhecimento (árvore, busca e documentos)

> **TL;DR:** Leitura: `GET /api/knowledge`, `/tree`, `/search`, `/doc/{id}`, `/doc?path=`. Gestão: `POST /api/knowledge/validate`, `POST|GET /api/knowledge/changes`, `GET /changes/{id}[/content]`, `POST /changes/{id}/approve|reject`.

## Contexto

A mesma navegação por níveis do `zk`, servida pela API, e a gestão (criar, alterar, excluir, mover) pelo executor `docs_write`. Guia em [consumo.md](../conhecimento/consumo.md); desenho da gestão em [gestao.md](../conhecimento/gestao.md). Faz parte da referência da API: índice em [api.md](../api.md).

## Conhecimento (tarefa 04)

### `GET /api/knowledge?project=&kind=&q=&limit=`

Índice plano de metadados (`project`, `kind` adr|doc|runbook = origem, `path` relativo, `title`, `mtime`, `size`, `seen_at`) e, desde 06/12/2026, os campos do front matter dos nós de `.docs/` (`doc_id`, `doc_kind`, `summary`, `tags`, `parent`, `status`, `updated`) e `tokens` (estimativa, bytes / 3,5); doc legado ou ADR vem com eles `null`. O conteúdo nunca é guardado. `q` busca no título, no summary e no `doc_id` (LIKE com `%`, `_` e `\` escapados; máximo 100 caracteres, sem caracteres de controle, senão 422). `project` desconhecido: 404. O coletor `knowledge` (1 h) indexa `docs/adr/*.md`, `.docs/**/*.md` (recursivo, até 4 pastas, sem pasta symlink, sem nomes começados por `.` ou `_`), `docs/runbooks/*.md` e `RUNBOOK*.md` na raiz de cada projeto com caminho; não segue symlink para fora do projeto, ignora arquivo acima de 1 MB, fora de UTF-8 ou que não é regular, e remove do índice o que sumiu do disco. Desenho em [conhecimento.md](../conhecimento.md).

### `GET /api/knowledge/tree?project=&depth=`

Árvore dos nós por projeto (só leitura, do banco): `{sampled_at, projects: [{project, root, orphans, legacy, count, tokens_total}]}`. Nó: `id`, `path`, `title`, `summary`, `kind` (do front matter), `status`, `tags`, `updated`, `bytes`, `tokens`, `issues` (quantidade), `children_count`, `children` (na ordem dos links do pai). `root` é o nó de `.docs/INDEX.md` (ou `null`); `orphans` são nós que a árvore não alcança (pai ausente ou ciclo adulterado); `legacy` são os docs sem front matter (`path`, `title`, `bytes`, `tokens`). `depth` 0 a 12 (padrão 12): abaixo dele `children` vem vazio e `children_count` diz quantos há. Sem `project`, todos. Projeto desconhecido: 404; parâmetro fora da regra: 422.

### `GET /api/knowledge/search?q=&tag=&project=&kind=&status=&limit=`

Busca nos docs de `.docs/` (nós e legados) sem acento e sem maiúscula: todas as palavras de `q` precisam aparecer em id, título, caminho, summary, tags ou no título de uma seção. `tag` repetível (E; até 8, `^[a-z0-9][a-z0-9-]{0,31}$`), `kind` (`index|guide|reference|decision|runbook|plan`), `status` (`draft|stable|deprecated`), `limit` 1 a 200 (padrão 50). Resposta `{count, total, results: [{project, id, path, title, summary, kind, status, tags, parent, bytes, tokens, score, sections: [{anchor, title, level, tokens}]}]}`; `sections` traz até 5 seções que casaram. Ordem: casamento no id/título antes de summary/tags. Entrada inválida: 422.

### `GET /api/knowledge/doc/{id}?project=&section=&toc=` · `GET /api/knowledge/doc?project=&path=&section=&toc=`

Um documento indexado: inteiro (sem o front matter), uma seção (`section` = âncora no padrão do GitHub, até 120 caracteres; a seção vai do título até o próximo de nível igual ou maior) ou só o mapa (`toc=1`, `content: null`). `project` é obrigatório (ids são únicos por projeto). Por id: só nós de `.docs/` e das [raízes extras](../conhecimento/esquema.md#raízes-extras); por `path`: qualquer caminho indexado (legado, ADR, runbook), comparado por igualdade com o índice. Resposta: `project`, `id`, `path`, `source` (adr|doc|runbook), `writable` (`false` fora de `.docs/`: raiz extra é somente leitura na gestão), `title`, `summary`, `kind`, `tags`, `parent`, `status`, `updated`, `bytes`, `tokens`, `sha256`, `mtime`, `indexed_at`, `stale_index` (arquivo mudou desde a coleta), `issues` (do `zk validate`), `toc` (`anchor`, `title`, `level`, `tokens`, `summary`), `section`, `content`, `content_bytes`, `content_tokens`.

Estas duas são as únicas rotas que leem arquivo no pedido: o caminho vem só da linha do índice (nunca do cliente), é recusado se absoluto, com `..` ou fora do projeto depois de resolvido, e o arquivo tem de ser regular, UTF-8 e até 256 KB. Erros: nó, caminho ou seção inexistentes, projeto sem caminho ou arquivo ausente/symlink para fora: 404; id relido diferente do pedido ("índice desatualizado"), caminho do índice inválido ou arquivo grande demais: 409; entrada fora da regra: 422. As rotas de leitura não escrevem (POST/PUT/PATCH/DELETE nelas: 405); a escrita é só pela gestão, abaixo.

## Gestão dos docs (fase 2)

Nenhuma destas rotas grava arquivo: o executor `z-cockpit-docs-writer` grava a partir do job `docs_write` aprovado. Regras e exemplos em [gestao.md](../conhecimento/gestao.md#operações-e-regras). Erro de corpo: 422 com `detail = [{field, message}]` em português; erro do zk ou de caminho: 422 (conflito de hash: 409) com `detail = [{field, message, code, path, line?, level}]`, onde `field` é `ops[i].path`, `ops[i].content`, `ops[i].base_sha256`, `ops[i]` ou `ops` (problema em outro arquivo, ex.: o pai que ainda linka). Corpo acima de 64 KB: 413.

Operação (`ops[]`, até 10, caminhos sem repetir): `{"op": "create", "path", "content"}` · `{"op": "update", "path", "content", "base_sha256"}` · `{"op": "delete", "path", "base_sha256", "reparent_children_to"?}` · `{"op": "move", "path", "new_path", "base_sha256", "content"?}`. `base_sha256` é o `sha256` que `GET /api/knowledge/doc` devolveu.

### `POST /api/knowledge/validate`

Qualquer principal autenticado (humano, agente com token; CSRF vale para cookie). Corpo `{project, ops, reason?}`. Resposta 200 `{ok, project, conflict, ops, errors, warnings}`; `ops[]` = `{op, path, new_path, base_sha256, after_sha256, bytes, tokens, id, auto, reparent_children_to}` (inclui os filhos realocados, `auto: true`); problema = `{level, code, path, msg, line?, op, introduced}`. Projeto fora da lista gravável ou sem pasta: 422; desconhecido: 404.

### `POST /api/knowledge/changes`

Só o `hil` com sessão `local` própria (agente, outro humano, stub e sessão emprestada: 403; sem sessão: 401). Corpo `{project, reason (3 a 200, uma linha, redigido), ops}`. 201 com a mudança (abaixo) em `proposed` e `job: {id, state: "requested"}`. 429 com 20 mudanças abertas no projeto.

### `GET /api/knowledge/changes?project=&state=&limit=` · `GET /api/knowledge/changes/{id}`

Leitura (segue `COCKPIT_AUTH_READS`). Mudança: `{id, project, state (proposed|approved|rejected|expired|applied|failed), reason, ops, plan_sha256, warnings, requested_by, requested_at, decided_by, decided_at, job_id, job: {id, state}, applied_at, commit, result_code (conflito|validacao|sujo|repositorio|git|interno), error, has_content}`. **Nunca devolve conteúdo.** A leitura expira mudanças cujo job passou de 24 h.

### `GET /api/knowledge/changes/{id}/content`

Só o `hil` (sessão local). `{id, state, ops: [{..., content}]}` enquanto a mudança está aberta; depois 410 (conteúdo apagado).

### `POST /api/knowledge/changes/{id}/approve` · `/reject`

Só o `hil` (sessão local), corpo vazio. `approve` revalida contra o disco (arquivo mudou ou regra quebrada: 409 com `detail` de problemas) e passa o job a `approved`; `reject` rejeita o job e apaga o conteúdo. Mudança fora de `proposed`: 409. `POST /api/jobs/{id}/approve|reject` num `docs_write`: 409 (só por aqui).

