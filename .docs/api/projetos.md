---
id: cockpit.api.projetos
title: "API: leitura básica, projetos, mudanças e PRDs"
summary: "Saúde, Hoje, lista de projetos, layout, memória de mudanças e PRDs/especificações versionados. Leia ao consumir dados de projeto."
kind: reference
tags: [api, projetos, hoje, mudancas, prds]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: leitura básica, projetos, mudanças e PRDs

> **TL;DR:** Rotas: `GET /api/health`, `/api/today`, `/api/projects`, `/api/settings/today_layout`, `/api/projects/{slug}/changes` (GET, POST, summaries) e `/api/projects/{slug}/docs` (GET, POST, PATCH).

## Contexto

Rotas de leitura básica (health, today, projects, layout) e por projeto: memória de mudanças e documentos PRD/spec. Faz parte da referência da API: índice em [api.md](../api.md).

## Endpoints disponíveis

### `GET /api/health`

Estado do próprio serviço.

```json
{ "ok": true, "db": "ok", "readonly": true, "sampled_at": "2026-12-01T23:17:02Z" }
```

### `GET /api/today`

Projetos ativos, contagem do parking lot e avisos.

- `active`: lista de projetos ativos (formato do projeto, abaixo).
- `parking_lot_count`: quantos projetos estão no parking lot (sem contar arquivados).
- `warnings`: textos de aviso. Hoje: mais de 3 ativos, e ativos sem próxima ação.
- `secret_alerts`: segredos críticos (obrigatórios, ou `secret` de prod) ausentes no cofre ou com rotação vencida: `[{project, env, key, reason, href}]` (fase 3 do zvault; ver [cofre.md](../cofre.md)).
- `load`: carga cognitiva, `{value, total, parts, active, pending_approvals, open_incidents, active_without_next}`; `total` (= `value`) é a soma das quatro parcelas e `parts` as traz como `{ativos, aprovacoes, incidentes, sem_proxima_acao}`. `aprovacoes` = jobs `requested` + tarefas em `proposta`; `incidentes` = `events` com `kind=incident` e `resolved_at` vazio. Os campos planos antigos continuam.

### `GET /api/projects?include_archived=false`

Todos os projetos. Arquivados ficam de fora, a menos que `include_archived=true`.

```json
{ "sampled_at": "…", "projects": [ { "slug": "z-cockpit", "...": "..." } ] }
```

**Formato do projeto:**

| Campo | Tipo | Significado |
| --- | --- | --- |
| `id` | inteiro | identificador interno |
| `slug` | texto | nome da pasta em `/data/git/z-one` (chave das rotas) |
| `name` | texto | nome exibido |
| `category` | texto | `saas`, `game`, `bot`, `infra`, `devocional` ou `outro` |
| `stage` | texto | `ideia`, `prototipo`, `mvp`, `beta`, `producao`, `manutencao` ou `arquivado` |
| `is_active` | booleano | conta na regra dos 3 |
| `parking_lot` | booleano | fora da regra dos 3, visível |
| `next_action` | texto ou nulo | próxima ação |
| `next_action_at` | data ou nulo | quando a próxima ação foi definida |
| `review_at` | data ou nulo | próxima revisão |
| `created_at`, `updated_at` | data | registros de criação e alteração |
| `rag` | texto | `red`, `yellow` ou `green`: o pior entre Operação e Momentum (ver `rag_detail`) |
| `rag_detail` | objeto | `level`, `reason` (qual eixo puxou), `unknown` (sinais sem dado), `operation` e `momentum`, cada um com `level` (`green`, `yellow`, `red` ou `unknown`) e `signals` (`level`, `value`, `reason` por sinal) |

### `GET /api/settings/today_layout`

Layout escolhido para a tela Hoje.

```json
{ "layout": "cards", "default": true }
```

`layout` é `cards`, `list` ou `stage`. `default: true` quando o Hil ainda não escolheu.

## Memória de mudanças

Depois de merge na `main`, push relevante, homologação ou produção, o agente registra a mudança. Os 30 registros mais recentes ficam completos; acima disso, quem concluiu a tarefa escreve um resumo dos mais antigos.

### `GET /api/projects/{slug}/changes?limit=30`

Devolve `full_count`, `full_limit` (30), `needs_summary`, `summaries` (mais novo primeiro) e `changes` (registros completos, mais novo primeiro).

### `POST /api/projects/{slug}/changes` (escrita)

```json
{ "env": "prod", "kind": "deploy", "ref": "abc123", "what_changed": "…", "why": "…",
  "files": ["server/app.py"], "verification": "…", "pending": "…" }
```

- `env`: `repo`, `homol` ou `prod`. `kind`: `merge`, `push`, `deploy` ou `outro`.
- `occurred_at`: opcional (padrão: agora, UTC). `files`: lista ou texto separado por vírgula.
- Resposta **201** com o registro, `full_count` e `needs_summary`. Com `needs_summary: true`, o agente deve resumir.

### `POST /api/projects/{slug}/changes/summaries` (escrita)

Corpo: `{ "body": "resumo…" }`. Resume todos os registros completos fora dos 30 mais recentes e guarda o período e a quantidade cobertos. **409** se não houver o que resumir.

## PRDs

Um PRD é um doc do `.docs/` do projeto com a tag `prd` no cabeçalho (fonte única; ver [fonte-unica.md](../fonte-unica.md)). A tag `prd` é reservada para PRDs: não a use como assunto de outro doc (aí ele apareceria na lista de PRDs). As seções de um PRD são filhos dele e não contam como PRDs à parte (um doc cujo pai também tem a tag `prd`). O texto e o histórico são os do doc e do git; ler e editar na tela Conhecimento. As rotas antigas `projects/{slug}/docs` e a tabela `project_docs` não existem mais.

### `GET /api/projects/{slug}/prds`

Lista os PRDs, sem o corpo: `{ "sampled_at", "project", "prds": [{ "id", "title", "summary", "status", "updated", "tokens", "path", "sections" }] }`. `id` é o id do doc (abre em `GET /api/knowledge/doc/{id}`); `status` é o do cabeçalho (`draft`, `stable`…); `sections` é o número de filhos diretos. Vem do índice do `zk`, que o coletor atualiza a cada hora e a gestão de docs atualiza ao gravar. Em `GET /api/agent/context`, o campo `prds` traz a mesma lista.
