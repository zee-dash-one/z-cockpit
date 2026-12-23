---
id: cockpit.modelo-dados.tabelas
title: "Modelo de dados: tabelas base"
summary: "Tabelas do núcleo, de observação append-only, bancos, espelho do cofre, ações e histórico, com colunas e papéis. Leia ao procurar o que uma tabela guarda."
kind: reference
tags: [modelo-dados, tabelas, sqlite]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-23
---

# Modelo de dados: tabelas base

## Contexto

Tabelas base do cockpit: núcleo (projetos, tarefas), observação append-only, bancos, espelho de metadados do cofre, ações e histórico. DDL em [`db/schema.sql`](../../db/schema.sql). Princípio em [modelo-dados.md](../modelo-dados.md).

## Núcleo

| Tabela | Papel |
| --- | --- |
| `projects` | uma linha por projeto; inclui `next_action`, `is_active`, `parking_lot` |
| `project_links` | repo, deploy, runbook, docs, preview |
| `milestones` | marcos com prazo; fonte única do "próximo marco" |

Campos importantes de `projects`:

- `slug` — chave estável, igual ao nome da pasta em `/data/git/z-one`
- `stage` — ideia, prototipo, mvp, beta, producao, manutencao, arquivado
- `is_active` — regra dos 3 (aviso, não bloqueio)
- `parking_lot` — fora do foco, revisão mensal
- `next_action` — o campo que sustenta o cockpit
- `review_at` — próxima revisão

Não há `status` nem `milestone`/`milestone_at` em `projects`: o estado do projeto é `stage` + `is_active`/`parking_lot`, e os marcos vivem só na tabela `milestones`.

### Tarefas: tipo, subtarefas e rotina

`tasks.kind` (`tarefa` padrão, `complexa`, `recorrente`), `tasks.parent_id` (subtarefa: id da complexa; um nível só; `ON DELETE CASCADE`) e `tasks.routine_id` (recorrente: a rotina que a dispara; `ON DELETE SET NULL`). Índice `idx_tasks_parent`. `POST` com `parent` cria subtarefa `<mãe>.NN`. `PATCH` com `parent` grava `parent_id` numa tarefa simples já existente e não troca `code`. O estado da complexa é derivado das subtarefas (`jobs_core.sync_parent`). Desenho em [cerebro-tipos-de-tarefa.md](../cerebro-tipos-de-tarefa.md).

### Tarefas: responsável

`tasks.assigned_to` (`TEXT`, nulo = sem responsável) guarda o slug do agente a quem a tarefa foi atribuída. É só dado: atribuir não executa nada, e os agentes leem em `GET /api/agent/context` (`assigned_to_me`). Sem chave estrangeira: a API valida contra a união de `jobs_core.AGENTS` e `agents.slug` ativos (`revoked_at IS NULL`). Índice `idx_tasks_assigned (assigned_to, status)`. A coluna entra em bancos existentes por `COLUMN_MIGRATIONS` (idempotente).

## Observação (append-only)

| Tabela | Conteúdo |
| --- | --- |
| `checks` | status HTTP, latência por URL e instante |
| `certs` | host, validade, dias restantes |
| `deploys` | ref, origem (`manual`/`ci`/`hook`/`job`), sucesso, nota, `env` (`homol`/`prod`), `commit_sha`, `job_id` (o runner grava uma linha por job `deploy` concluído; índice único parcial em `job_id`) |
| `backups` | serviço, caminho, tamanho, sucesso |
| `quotas` | provedor, janela, usado, limite, reset |
| `agent_runs` | agente, modelo, tarefa, status, tokens, quota antes/depois, artefato, erro |

`agent_runs.quota_before`/`quota_after` medem **consumo de free tier**, não dinheiro. Custo em R$ fica fora do escopo.

## Bancos de dados

| Tabela | Papel |
| --- | --- |
| `databases` | registro curado: projeto, motor, escopo, caminho, criticidade, orçamento |
| `db_stats` | observação append-only por coleta |
| `net_targets` | alvos de sonda de rede definidos pelo dono: `label`, `kind` (`tcp`\|`dns`), `host`, `port`, `enabled` (máximo 20) |
| `net_traffic` | contadores `rx_bytes`/`tx_bytes` por interface (`iface`, `ts`), 1 linha por minuto, só bytes agregados; chave (`iface`,`ts`); a taxa é calculada na leitura |
| `net_samples` | medição por alvo e coleta (`ok`, `latency_ms`, `error` em categoria fixa); `target_id` NULL = Tailscale, com `detail` JSON só de campos seguros; CASCADE ao apagar o alvo |

`databases.engine` aceita `sqlite`, `d1`, `convex`, `supabase`, `postgres`, `outro`. Só `sqlite` tem arquivo e, portanto, `db_stats`. `scope` separa `production` de `local`/`dev` — a cópia local nunca representa a produção.

`db_stats` guarda: tamanho (db + wal + shm), páginas, páginas livres, modo journal, hash do schema, `user_version`, última escrita, resultado do `quick_check` e tempo de abertura. Detalhes em [bancos.md](../bancos.md).

## Cofre (fase 2)

O cockpit **não guarda segredo**. Guarda o espelho de metadados do componente `zvault`:

| Tabela | Papel |
| --- | --- |
| `secrets` | projeto, ambiente, chave, referência, sensibilidade, obrigatória, prazo, última troca do valor, último uso, última leitura, presença (escrita só pelo coletor `vault`) |
| `secret_access` | auditoria de revelação pelo cockpit (ator, ação, resultado, hora), sem valor; rotação não passa pelo cockpit |

`secrets.ref` aponta para o cofre (`z-vault://devotio/prod/STRIPE_SECRET_KEY`). O valor cifrado vive só no `vault.db` do `zvault`, com chave própria. Detalhes em [cofre.md](../cofre.md).

## Ações e histórico

| Tabela | Conteúdo |
| --- | --- |
| `jobs` | pedido de execução com `state`, payload fixo, aprovação e resultado; `template_id` quando criado pela UI a partir de modelo fixo; `kind` em `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (este liga a uma linha de `knowledge_changes`, ver [conhecimento-derivacao.md](conhecimento-derivacao.md)) |
| `agent_run_grants` | permissão de execução por agente (tarefa 40): `auto_run`, `tiers_json`, `repos_json`, `daily_limit`, `expires_at` (NULL = sem limite), `allow_sensitive`, quem concedeu e revogou; uma ativa por agente (índice único parcial `revoked_at IS NULL`), histórico preservado. Job pré-aprovado por ela tem `approved_by = 'permissão:<agente>'` |
| `collect_requests` | pedido de coleta sob demanda (`/api/sync`, `/api/databases/{id}/check`, `/api/network/targets/{id}/check`); executado pelo timer de coletores |
| `events` | incidente, decisão, nota, alerta; `resolved_at` para fechar |

Estados de `jobs`: `requested` → `approved` ou `rejected` → `running` → `done` ou `failed`; `expired` após 24h sem aprovação.

Estados de `collect_requests`: `requested` → `running` → `done` ou `failed`.
