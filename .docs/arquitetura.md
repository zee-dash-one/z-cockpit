# Arquitetura

## Desenho

```
navegador (LAN / Tailscale)
  │ https://z-server-01.../cockpit/
  ▼
nginx :443  (bloco TLS atual de /opt/zlab/nginx/nginx.conf)
  ├─ /cockpit/        → 127.0.0.1:9090  (SPA + API no mesmo processo)
  └─ /cockpit/api/    → 127.0.0.1:9090/api/
                              │
                              ├─ SQLite  /opt/data/z-cockpit/cockpit.db  (WAL)
                              ├─ coletores   z-cockpit-collect.timer (1–10 min)
                              ├─ runner      z-cockpit-runner (jobs aprovados)
                              └─ broker      /run/z-vault/broker.sock
                                                 └─ z-vault  /opt/data/z-vault/vault.db
```

Um processo HTTP, um banco, três unidades systemd. O runner é separado do servidor de propósito: **requisição HTTP nunca executa comando**.

## Stack

| Camada | Escolha | Motivo |
| --- | --- | --- |
| Backend | Python 3 + FastAPI + Uvicorn | validação de payload e rotas claras; já é a linguagem do `zlab-dashboard` |
| Banco | SQLite (WAL) | mesmo padrão de `notifications.db`; backup por cópia |
| Frontend | Vite + Svelte, build estático | bundle pequeno, sem runtime; herda os tokens de cor do portal |
| Estático | servido pelo FastAPI (`web/dist`) | um processo só; sem novo bind mount no nginx |
| Unidade | systemd, `127.0.0.1` | padrão de `zlab-dashboard.service` |

**Por que não Supabase/Convex no cockpit:** eles são stack de produto (`devotio` usa Convex, `neon-maze` usa Supabase). No cockpit, uma nuvem externa vira dependência e custo para a única tela que precisa funcionar quando o resto está quebrado. O ecossistema já é local-first.

**Por que não Next.js:** seria um segundo frontend, com outra cara e outro build, para uma tela de um usuário. A SPA estática mantém "uma caixa, um deploy".

## Componentes

| Componente | Responsabilidade |
| --- | --- |
| `server/app.py` | rotas HTTP, validação, montagem do estático |
| `server/db.py` | conexão WAL, migrações, `busy_timeout` |
| `server/collectors/*` | cada fonte de observação, idempotente por `slug` |
| `server/runner.py` | consome `jobs` aprovados, executa com timeout, grava resultado |
| `web/` | SPA: 5 rotas + tabela de portfólio + edição inline |
| `cli/proj` | escrita rápida no terminal (`next`, `active`, `stage`, `note`) |
| `db/schema.sql` | DDL |

Componente externo: `zvault` (pacote próprio, banco e chave próprios), consumido pelo broker e pela CLI. O cockpit guarda só metadados. Ver [cofre.md](cofre.md).

## Fluxo de leitura

1. Coletor escreve linhas append-only (`checks`, `deploys`, `agent_runs`…).
2. `GET /api/today` e `GET /api/projects` calculam o estado atual (última linha por chave) e o RAG.
3. Resposta com `sampled_at` por bloco. Se um bloco está velho, vem `stale: true` e a idade.
4. A SPA renderiza; se a API falhar, mostra o último snapshot em `localStorage` com banner.

## Fluxo de escrita e aprovação (duas fases)

```
produtor (agente/script)          UI (você)                 runner
      │                              │                        │
      ├─ POST /api/jobs ────────────►│                        │
      │  state=requested             │                        │
      │  payload fixo                │                        │
      │                              ├─ POST /api/jobs/:id/approve
      │                              │  state=approved        │
      │                              │                        ├─ pega approved
      │                              │                        ├─ executa (timeout, allowlist)
      │                              │                        └─ done/failed + event
```

Regras:

- A UI **aprova jobs existentes**; ela nunca cria nem compõe comando.
- `POST /api/jobs` exige token de produtor (`/opt/data/z-cockpit/producer.token`).
- `kind` é fechado: `run_agent`, `deploy`, `restart_service`, `backup`.
- Job não aprovado expira em 24h.
- Toda execução grava `exit_code`, `log_path` e um `event`.

## Coletores

| Coletor | Cada | Fonte |
| --- | --- | --- |
| git | 5 min | `git log`, `status --porcelain`, ahead/behind |
| http | 2 min | HEAD/GET nas URLs de produção, 3-strike |
| tls | 1 h | `openssl s_client` |
| docker | 5 min | `docker ps` + mapa projeto→container |
| todo | 10 min | `.todo/*.md` (checkbox) |
| adr | 1 h | `docs/adr/*.md` e `.docs/` |
| quotas | 1 h | `agent-control.sh status`, `rate-limiter.sh status` |
| backups | 1 h | mtime de `/home/melchior/backups` |
| sqlite | 15 min (stats) / 1 dia (quick_check) | registro `databases`, abertura `mode=ro` |
| vault | 15 min | metadados do `zvault`, nunca valores |
| notificações | 1 min | leitura de `notifications.db` (cópia) |

Todos são **pull**. O push existe só para deploy e agente, via `POST /api/jobs` e `POST /api/projects/:slug/events`.

O coletor de banco só lê: abre cada `databases.path` com `mode=ro` e `query_only`, mede tamanho/páginas/WAL e roda `quick_check` na janela definida. Nunca escreve, nunca faz `VACUUM`, nunca abre `mode=rw`. Regras completas em [bancos.md](bancos.md).

## Integração com o portal

O `index.html` do homelab tem os cards hardcoded num array `apps`. O caminho é:

1. **Agora:** adicionar um card "Cockpit" apontando para `/cockpit/`.
2. **Depois:** o portal passa a gerar os cards a partir de `GET /api/projects?view=cards`, eliminando a duplicação.

Não é pré-requisito do MVP.

## Degradação

| Falha | Comportamento |
| --- | --- |
| coletor parado | bloco marcado `stale`, com idade; nunca esconde |
| API fora | SPA usa último snapshot local + banner |
| banco | WAL + `busy_timeout`; backup diário em `/home/melchior/backups` |
| job órfão | expira em 24h |
| dois escritores | WAL resolve; escrita curta e com retry |
