---
id: cockpit.modelo-dados.conhecimento-derivacao
title: "Modelo de dados: conhecimento e derivação"
summary: "Tabelas do índice de conhecimento e os valores calculados na API (não gravados). Leia ao ler estado atual, RAG ou o índice de docs."
kind: reference
tags: [modelo-dados, conhecimento, derivacao]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-06
---

# Modelo de dados: conhecimento e derivação

## Contexto

Tabelas do conhecimento (índice dos `.docs/`) e a lista do que é calculado na API em vez de gravado. Ver [conhecimento.md](../conhecimento.md).

## Conhecimento

| Tabela | Conteúdo |
| --- | --- |
| `decisions` | índice de ADR: caminho do markdown, título, data |
| `knowledge_docs` | índice do coletor `knowledge` (ADRs, `.docs/` recursivo, runbooks): `kind` (origem), `path`, `title`, `mtime`, `size`, `seen_at` e, nos nós de `.docs/`, o front matter do zk: `doc_id` (único por projeto, índice parcial), `doc_kind`, `summary`, `tags_json`, `parent_id`, `status`, `updated`, mais `tokens`, `sha256`, `issues_json` (até 10 problemas do `zk validate`) e `child_order` (06/12/2026) |
| `knowledge_sections` | mapa de seções (`##`, `###`) de cada doc de `.docs/`: `ord`, `anchor`, `title` (redigido), `level`, `bytes`, `tokens`; apaga em cascata com o doc |
| `knowledge_changes` | gestão dos docs (fase 2): uma mudança proposta pelo `hil`. `project_id`/`project_slug`, `repo_path` (pasta real validada), `reason` (redigido), `ops_json` (metadados: op, caminhos, sha256 antes/depois, bytes, tokens, id, `auto`), `content_json` (conteúdos, **só enquanto aberta**; vira NULL no estado final), `plan_sha256` (vai no payload do job), `warnings_json`, `state` (proposed, approved, rejected, expired, applied, failed), quem pediu e decidiu, `job_id`, `commit_sha`, `result_code`, `error`. Sem FK (histórico sobrevive). Triggers: plano, alvo e autoria imutáveis; conteúdo só pode ser apagado; job fixado uma vez; estado final não muda |

Não guarda o texto (exceção: o conteúdo proposto de uma mudança aberta, apagado ao terminar). O arquivo versionado no repositório é a fonte; a rota `GET /api/knowledge/doc` lê o arquivo no pedido. `jobs.kind` ganhou `docs_write`: a migração recria `jobs` com a CHECK nova (mesmos ids, colunas, índices e triggers), como já fazia com `routines`. Ver [conhecimento.md](../conhecimento.md).

## Derivação (calculado na API, não gravado)

| Valor | Regra |
| --- | --- |
| `last_commit` | linha mais recente do coletor git |
| `uptime` | proporção de `checks.ok` na janela (24h/7d) |
| `tls_days_left` | `certs` mais recente por host |
| `rag.operation` | pior sinal entre deploy, uptime, backup, cert, quota, banco, segredo |
| `db.health` | pior sinal entre os bancos `sqlite` do projeto (ver [bancos.md](../bancos.md)) |
| `vault.health` | pior sinal entre os segredos do projeto (ver [cofre.md](../cofre.md)) |
| `db.growth_24h` | `size_bytes` atual menos o de 24h atrás |
| `next_milestone` | marco de `milestones` com `done_at` nulo e menor `due_at` |
| `rag.momentum` | pior entre commit e próxima ação (vazia: vermelho se ativo, amarelo se no parking lot) |
| `rag.level` | pior entre os dois eixos |
| `load` | ativos + aprovações + incidentes abertos + ativos sem próxima ação |

Nada disso é coluna. Se a regra mudar, o histórico continua válido.
