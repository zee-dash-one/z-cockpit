---
id: cockpit.arquitetura
title: "Arquitetura do cockpit"
summary: "Desenho, unidades systemd, stack, componentes, fluxos de leitura e escrita com aprovação, coletores, portal e degradação. Leia antes de mexer em serviços, coletores ou no fluxo de jobs."
kind: reference
tags: [arquitetura, coletores, systemd, jobs]
parent: cockpit
status: stable
updated: 2026-12-18
---

# Arquitetura

## Contexto

Arquitetura do cockpit: um processo HTTP (FastAPI), um banco SQLite, três unidades systemd e coletores em pull. Estado: no ar. Leia ao mexer em serviços, coletores, no fluxo de aprovação de jobs ou na degradação. Tabelas em [modelo-dados.md](modelo-dados.md); regras de acesso em [seguranca.md](seguranca.md).

## Como ler só uma parte

```sh
python3 zk show cockpit.arquitetura --toc
python3 zk show cockpit.arquitetura#coletores
```

## Desenho

```
navegador (LAN / Tailscale)
  │ https://${COCKPIT_HOST}.../cockpit/
  ▼
nginx :443  (bloco TLS atual de /opt/zlab/nginx/nginx.conf)
  ├─ /cockpit/                 → 301 para /cockpit/app/ (não há mais casca na raiz)
  ├─ /cockpit/app/             → estático: front de web/app (/opt/data/z-cockpit/www/app/)
  ├─ /cockpit/snapshot.json    → estático: último snapshot gravado pelo timer
  └─ /cockpit/api/             → 127.0.0.1:9090/api/  (FastAPI)
                              │
                              ├─ SQLite  /opt/data/z-cockpit/cockpit.db  (WAL)
                              ├─ coletores   z-cockpit-collect.timer (1–10 min; executa collect_requests; grava snapshot.json)
                              ├─ runner      z-cockpit-runner (jobs aprovados)
                              └─ broker      /run/z-vault/broker.sock          (fase 2)
                                                 └─ z-vault  /opt/data/z-vault/vault.db
```

Os blocos `/cockpit/` e `/cockpit/api/` só aceitam `GET POST PUT PATCH DELETE` (a UI usa `PUT` e `DELETE` em
permissões, alvos de rede e bancos) e corpo de 16 KB; o editor do conhecimento (`/cockpit/api/knowledge`) sobe para 64 KB.
A raiz `/cockpit/` responde 301 para `/cockpit/app/` desde 12/12/2026; o `www/index.html` antigo fica guardado como backup.

Um processo HTTP, um banco, três unidades systemd, todas com o usuário de sistema `zcockpit` (sem `DynamicUser`):

| Unidade | Rede | Papel |
| --- | --- | --- |
| `z-cockpit.service` | só `127.0.0.1` (`IPAddressAllow=localhost`) | API HTTP |
| `z-cockpit-collect.service` + `.timer` | saída liberada (http/tls) | coletores, pedidos de coleta, `snapshot.json` |
| `z-cockpit-runner.service` | conforme o `kind` | jobs aprovados |

O runner e os coletores são separados do servidor de propósito: **requisição HTTP nunca executa comando**.

## Stack

| Camada | Escolha | Motivo |
| --- | --- | --- |
| Backend | Python 3 + FastAPI + Uvicorn | validação de payload e rotas claras; já é a linguagem do `zlab-dashboard` |
| Banco | SQLite (WAL) | mesmo padrão de `notifications.db`; backup por cópia |
| Frontend | Vite + Svelte, build estático | bundle pequeno, sem runtime; herda os tokens de cor do portal |
| Estático | servido pelo nginx (front de `web/app` publicado em `/opt/data/z-cockpit/www/` pelo job `deploy` com `deploy/publish-front.sh <commit>`; o manual `deploy/publish-web.sh` continua disponível, junto com `snapshot.json`) | a tela abre mesmo com a API fora; o diretório já está montado no container do nginx |
| Unidade | systemd, usuário `zcockpit`; HTTP só em `127.0.0.1` | hardening no padrão de `zlab-dashboard.service`, sem `DynamicUser` |

**Por que não Supabase/Convex no cockpit:** eles são stack de produto (`devotio` usa Convex, `neon-maze` usa Supabase). No cockpit, uma nuvem externa vira dependência e custo para a única tela que precisa funcionar quando o resto está quebrado. O ecossistema já é local-first.

**Por que não Next.js:** seria um segundo frontend, com outra cara e outro build, para uma tela de um usuário. A SPA estática mantém "uma caixa, um deploy".

## Componentes

| Componente | Responsabilidade |
| --- | --- |
| `server/app.py` | rotas HTTP e validação (o estático é do nginx) |
| `server/snapshot.py` | grava `snapshot.json` (mesmo conteúdo de `/api/today`, com `sampled_at`) de forma atômica ao fim de cada ciclo do timer, em `COCKPIT_WWW` (padrão `/opt/data/z-cockpit/www`); falha ali não derruba os coletores |
| `server/db.py` | conexão WAL, migrações, `busy_timeout` |
| `server/collectors/*` | cada fonte de observação, idempotente por `slug` |
| `server/runner.py` | consome `jobs` aprovados, executa com timeout, grava resultado |
| `web/` | SPA: 5 rotas + tabela de portfólio + edição inline |
| `cli/proj` | escrita rápida no terminal (`next`, `active`, `stage`, `note`, `db add`, `db scan`) |
| `db/schema.sql` | DDL |

Componente externo (fase 2): `zvault` (pacote próprio, banco e chaves próprios), consumido pelo broker e pela CLI. O cockpit guarda só metadados. Ver [cofre.md](cofre.md).

## Fluxo de leitura

1. Coletor escreve linhas append-only (`checks`, `deploys`, `agent_runs`…).
2. `GET /api/today` e `GET /api/projects` calculam o estado atual (última linha por chave) e o RAG.
3. Resposta com `sampled_at` por bloco. Se um bloco está velho, vem `stale: true` e a idade.
4. A SPA renderiza; se a API falhar, lê `/cockpit/snapshot.json` (servido pelo nginx) e mostra o selo com a idade do snapshot.

## Fluxo de escrita e aprovação (duas fases)

```
produtor (agente/script)          UI (você)                 runner
      │                              │                        │
      ├─ POST /api/jobs ────────────►│                        │
      │  state=requested             │                        │
      │  payload fixo                │                        │
      │                              ├─ (ou) POST /api/jobs/from-template
      │                              │  só o id do modelo     │
      │                              ├─ POST /api/jobs/:id/approve
      │                              │  state=approved        │
      │                              │                        ├─ pega approved
      │                              │                        ├─ executa (timeout, allowlist)
      │                              │                        └─ done/failed + event
```

Regras:

- A UI aprova jobs e só cria job a partir de **modelo fixo definido no servidor** (envia o id do modelo, nunca conteúdo). Ela nunca compõe comando. Todo job passa por aprovação, e só o `melchior` aprova.
- `POST /api/jobs` exige token de produtor (`/opt/data/z-cockpit/producer.token`).
- `kind` é fechado: `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (gestão dos docs, executor próprio: [conhecimento/gestao.md](conhecimento/gestao.md)).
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
| backups | 1 h | mtime de `${COCKPIT_BACKUP_DIR}` |
| sqlite | 15 min (stats); `quick_check` semanal <200MB, mensal >200MB, pula >2GB | registro `databases`, abertura `mode=ro` |
| vault (fase 2) | 15 min | metadados do `zvault`, nunca valores |
| notificações | 1 min | leitura de `notifications.db` (cópia) |

Todos são **pull**. O push existe só para deploy e agente, via `POST /api/jobs`, `POST /api/ingest/*` e `POST /api/projects/:slug/events`.

**Coleta sob demanda:** `POST /api/sync` e `POST /api/databases/{id}/check` só gravam uma linha em `collect_requests`. O timer de coletores pega os pedidos pendentes no próximo ciclo, executa e registra o resultado na mesma linha.

**Sem coletor ("não monitorado"):** free tiers, DNS, terminal web e drift de `.env`. O 9router tem coletor para o OpenRouter por conta (o exportador ainda não está instalado): ver [motor-alertas.md](agendamento/motor-alertas.md).

O coletor de banco só lê: abre cada `databases.path` com `mode=ro` e `query_only`, mede tamanho/páginas/WAL e roda `quick_check` na janela definida. Nunca escreve, nunca faz `VACUUM`, nunca abre `mode=rw`. Regras completas em [bancos.md](bancos.md).

## Integração com o portal

O `index.html` do homelab tem os cards hardcoded num array `apps`. O caminho é:

1. **Feito (12/12/2026):** card "Cockpit" apontando para `/cockpit/app/` (a raiz `/cockpit/` redireciona).
2. **Depois:** o portal passa a gerar os cards a partir de `GET /api/projects?view=cards`, eliminando a duplicação.

Não é pré-requisito do MVP.

## Degradação

| Falha | Comportamento |
| --- | --- |
| coletor parado | bloco marcado `stale`, com idade; nunca esconde |
| API fora | nginx continua servindo a casca e `snapshot.json`; a tela mostra o snapshot com selo de idade |
| timer parado | `snapshot.json` envelhece e o selo de idade mostra isso; nunca aparece como atual |
| banco | WAL + `busy_timeout`; backup diário em `${COCKPIT_BACKUP_DIR}` |
| job órfão | expira em 24h |
| pedido de coleta sem executor | fica `requested`; a tela mostra a idade do pedido |
| dois escritores | WAL resolve; escrita curta e com retry |

## Fora do escopo

- webhook do GitHub (polling local basta; os repositórios são locais)
- Grafana ou Prometheus
- custo em reais
- exposição pelo Funnel
- rotação de segredo pelo cockpit (só na CLI do `zvault`)

## Modos de falha

| Falha | Comportamento esperado |
| --- | --- |
| coletor parado | bloco `stale` com idade; a tela não mente |
| API fora | nginx serve a casca e `snapshot.json` (gravado pelo timer) com selo de idade |
| banco corrompido | restaurar do backup diário; WAL reduz a janela |
| job órfão | expira em 24h |
| escrita concorrente | WAL + retry curto; `409` em conflito |
| runner travado | job em `running` há >2× o timeout é marcado `failed` |
