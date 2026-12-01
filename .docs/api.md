# API

Base: `https://${COCKPIT_HOST}.../cockpit/api/` → `127.0.0.1:9090/api/`.
Tudo JSON. Leitura é `GET`. Escrita exige header `X-Cockpit: 1` (ver [seguranca.md](seguranca.md)).

Papéis: só o `melchior` aprova/rejeita jobs e revela segredos; MALICE e SIX têm só leitura. **Pendência:** o mecanismo de autenticação que distingue esses papéis ainda não foi decidido (ver [seguranca.md](seguranca.md#pendência-autenticação-de-pessoas)).

Nenhuma rota executa comando. As rotas que pedem execução só gravam um pedido (`jobs` ou `collect_requests`).

## Leitura

| Método | Rota | Devolve |
| --- | --- | --- |
| GET | `/api/today` | foco, alertas, aprovações, agentes, parados, marcos, carga |
| GET | `/api/projects` | lista com filtros `stage`, `rag`, `active`, `tag` |
| GET | `/api/projects/{slug}` | detalhe, links, histórico e RAG |
| GET | `/api/agents?range=7d` | execuções e KPIs por agente/modelo |
| GET | `/api/jobs?state=requested` | fila de jobs |
| GET | `/api/job-templates` | modelos fixos de job definidos no servidor (id, `kind`, resumo, projeto) |
| GET | `/api/databases?slug=&engine=&scope=` | bancos registrados com a última coleta |
| GET | `/api/databases/{id}` | histórico de `db_stats` e saúde |
| GET | `/api/secrets?slug=&env=` | (fase 2) metadados dos segredos, nunca valores |
| GET | `/api/secrets/health` | (fase 2) ausentes, rotação vencida, cofre trancado |
| GET | `/api/infra` | host, backups, certs, quotas, bancos, cofre, docker |
| GET | `/api/knowledge` | índice de ADR, runbooks e `.docs/` |
| GET | `/api/health` | estado do próprio cockpit |

### `/api/today`

```json
{
  "sampled_at": "2026-12-01T12:00:00Z",
  "load": 6,
  "focus": [
    { "slug": "devotio", "next_action": "Configurar Stripe sandbox", "rag": "amarelo", "reason": "momentum: sem commit há 6d" }
  ],
  "alerts": [
    { "severity": "critical", "kind": "cert", "slug": "neon-maze", "message": "TLS expira em 5 dias", "since": "2026-12-01T09:00:00Z" }
  ],
  "approvals": [
    { "job_id": 42, "slug": "z-bots", "kind": "run_agent", "summary": "codex-light: revisar fila do Telegram", "requested_at": "2026-12-01T11:40:00Z" }
  ],
  "agents": { "running": 1, "failed_24h": 2, "queue": 3 },
  "stalled": [
    { "slug": "z-academy", "days": 21, "last_commit": "2026-11-10" }
  ],
  "milestones": [
    { "slug": "devotio", "title": "Beta fechado", "due_at": "2026-12-15", "days": 14 }
  ],
  "stale": { "git": false, "http": false, "quotas": true }
}
```

`stale.*` indica coletor atrasado. A SPA mostra selo, não esconde o bloco.

### `/api/projects`

```json
{
  "items": [
    {
      "slug": "devotio",
      "name": "Devotio",
      "category": "saas",
      "stage": "beta",
      "is_active": 1,
      "parking_lot": 0,
      "next_action": "Configurar Stripe sandbox",
      "next_milestone": { "id": 3, "title": "Beta fechado", "due_at": "2026-12-15" },
      "rag": { "level": "amarelo", "operation": "verde", "momentum": "amarelo", "reason": "momentum: sem commit há 6d" },
      "last_commit": "2026-11-25T18:00:00Z",
      "last_deploy": "2026-11-24T10:00:00Z",
      "databases": [
        { "id": 7, "label": "devotio", "engine": "sqlite", "scope": "local", "health": "amarelo", "size_bytes": 8986624, "growth_24h": 0 }
      ],
      "links": { "repo": "git@github.com:hilderney/devotio.git", "deploy": "https://..." }
    }
  ]
}
```

## Escrita (UI)

| Método | Rota | Corpo |
| --- | --- | --- |
| PATCH | `/api/projects/{slug}` | `next_action`, `next_action_at`, `stage`, `is_active`, `parking_lot`, `review_at` |
| POST | `/api/projects/{slug}/milestones` | `title`, `due_at` |
| PATCH | `/api/milestones/{id}` | `title`, `due_at`, `done_at` |
| POST | `/api/projects/{slug}/events` | `kind`, `severity`, `body` |
| POST | `/api/jobs/from-template` | `{ "template_id": "..." }`; cria job `requested` a partir do modelo fixo |
| POST | `/api/jobs/{id}/approve` | `{ "confirm": true }`; só `melchior` |
| POST | `/api/jobs/{id}/reject` | `{ "reason": "..." }`; só `melchior` |
| POST | `/api/databases` | `slug`, `label`, `engine`, `scope`, `path`, `role`, `critical`, `budget_mb` |
| PATCH | `/api/databases/{id}` | `label`, `critical`, `budget_mb`, `scope`, `notes` |
| POST | `/api/databases/{id}/check` | grava pedido em `collect_requests`; `202` com `request_id` |
| POST | `/api/secrets/{id}/reveal` | (fase 2) `{ "confirm": true }`; só `melchior`; devolve um valor, `no-store` |
| PATCH | `/api/secrets/{id}` | (fase 2) `required`, `rotate_days`, `sensitivity`, `notes` |
| POST | `/api/secrets/sync` | (fase 2) grava pedido de leitura de metadados do `zvault`; `202` |
| POST | `/api/sync` | grava pedido em `collect_requests` (`collector`, padrão `all`); `202` com `request_id` |
| POST | `/api/events/{id}/resolve` | fecha incidente |

`PATCH` é parcial: só os campos enviados mudam. Resposta 200 com o recurso atualizado.

**Jobs pela UI:** `from-template` aceita só o id de um modelo definido no servidor. O `kind`, o projeto e o `payload` vêm do modelo; qualquer outro campo no corpo é recusado com 400. O job criado passa pela aprovação como qualquer outro.

**Coleta sob demanda:** `/api/sync` e `/api/databases/{id}/check` não executam nada. O timer de coletores pega o pedido no próximo ciclo, executa e grava `state`, `ended_at` e `error` em `collect_requests`.

**Rotação de segredo:** não existe rota. Rotação só pela CLI (`zvault rotate`); o cockpit mostra "rotação vencida" (ver [cofre.md](cofre.md)).

### Reveal

```json
POST /api/secrets/12/reveal
{ "confirm": true }

200 {"value": "sk_live_...", "expires_in": 30, "env": "homol"}
403 {"error": "prod_requires_terminal", "detail": "Use: zvault get devotio prod STRIPE_SECRET_KEY"}
```

O valor vai direto para a área de transferência com expiração; nunca entra no DOM, no `localStorage` ou em log. `prod` responde 403 por padrão.

## Escrita (produtor)

Exige token de produtor, não o header da UI.

| Método | Rota | Corpo |
| --- | --- | --- |
| POST | `/api/jobs` | `kind`, `slug`, `summary`, `payload`, `requested_by` |
| POST | `/api/ingest/deploy` | `slug`, `ref`, `ok`, `source` |
| POST | `/api/ingest/agent-run` | `slug`, `agent`, `model`, `task`, `status`, `tokens` |

`payload` é validado contra o schema do `kind`. Comando arbitrário é recusado com 422.

## Erros

| Código | Quando |
| --- | --- |
| 400 | corpo inválido |
| 401 | token de produtor ausente/errado |
| 403 | escrita sem `X-Cockpit: 1`, origem diferente ou papel sem permissão (aprovar/revelar é só `melchior`) |
| 404 | slug/job/modelo inexistente |
| 409 | job já aprovado/executado; edição concorrente |
| 422 | `kind` fora da allowlist ou payload inválido |
| 429 | rate limit de escrita (60/min) |

Formato: `{ "error": "codigo_curto", "detail": "texto para humano" }`.
