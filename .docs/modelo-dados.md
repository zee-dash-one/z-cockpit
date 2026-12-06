# Modelo de dados

Banco: `/opt/data/z-cockpit/cockpit.db`, SQLite com WAL. DDL em [`../db/schema.sql`](../db/schema.sql).

## Princípio

**Append-only para observação, estado atual derivado.** `checks`, `deploys`, `agent_runs`, `quotas` só crescem. A situação atual é a última linha por chave. Histórico sai de graça e o banco pode ser reconstruído a partir dos eventos.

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

`db_stats` guarda: tamanho (db + wal + shm), páginas, páginas livres, modo journal, hash do schema, `user_version`, última escrita, resultado do `quick_check` e tempo de abertura. Detalhes em [bancos.md](bancos.md).

## Cofre (fase 2)

O cockpit **não guarda segredo**. Guarda o espelho de metadados do componente `zvault`:

| Tabela | Papel |
| --- | --- |
| `secrets` | projeto, ambiente, chave, referência, sensibilidade, obrigatória, prazo, última troca do valor, último uso, última leitura, presença (escrita só pelo coletor `vault`) |
| `secret_access` | auditoria de revelação pelo cockpit (ator, ação, resultado, hora), sem valor; rotação não passa pelo cockpit |

`secrets.ref` aponta para o cofre (`z-vault://devotio/prod/STRIPE_SECRET_KEY`). O valor cifrado vive só no `vault.db` do `zvault`, com chave própria. Detalhes em [cofre.md](cofre.md).

## Ações e histórico

| Tabela | Conteúdo |
| --- | --- |
| `jobs` | pedido de execução com `state`, payload fixo, aprovação e resultado; `template_id` quando criado pela UI a partir de modelo fixo |
| `agent_run_grants` | permissão de execução por agente (tarefa 40): `auto_run`, `tiers_json`, `repos_json`, `daily_limit`, `expires_at` (NULL = sem limite), `allow_sensitive`, quem concedeu e revogou; uma ativa por agente (índice único parcial `revoked_at IS NULL`), histórico preservado. Job pré-aprovado por ela tem `approved_by = 'permissão:<agente>'` |
| `collect_requests` | pedido de coleta sob demanda (`/api/sync`, `/api/databases/{id}/check`, `/api/network/targets/{id}/check`); executado pelo timer de coletores |
| `events` | incidente, decisão, nota, alerta; `resolved_at` para fechar |

Estados de `jobs`: `requested` → `approved` ou `rejected` → `running` → `done` ou `failed`; `expired` após 24h sem aprovação.

Estados de `collect_requests`: `requested` → `running` → `done` ou `failed`.

## Rotinas, portão e eventos (plano 09, fase 1)

Desenho em [agendamento.md](agendamento.md); regras em `server/routines.py` e `server/gate.py`.

| Tabela | Conteúdo |
| --- | --- |
| `routines` | a rotina: `name` (único entre as não apagadas), `owner` (`servidor` ou agente), gatilho (`trigger_kind` `cron`/`intervalo`/`evento`, `trigger_expr`, `timezone`), ação (`action_kind` da lista fechada, `action_params_json` validado), `enabled`, pausa (`paused_at`, `paused_by` = hil ou `portão`, `paused_reason`), `fail_streak`, `next_due_at` (UTC), `last_due_at`, `max_retries`, `retry_delays_json`, `heartbeat_timeout_min` (NULL = padrão global), `deleted_at` (soft delete) |
| `routine_runs` | cada disparo ou nova tentativa: `scheduled_for`, `attempt` (1 = disparo, 2–4 = tentativas), `state`, `decision` do portão + `reason`, `failure_kind`, `job_id` (ação de job único), `not_before` (tentativa agendada), `local_day` e `counted` (limite do dia), `result_json`. `UNIQUE(routine_id, scheduled_for, attempt)` |
| `gate_rules` | regras de execução: `routine_id` (NULL = global), `kind`, `params_json`, `enabled`; uma por tipo e escopo (`UNIQUE(COALESCE(routine_id, 0), kind)`) |
| `routine_settings` | padrões globais (chave/valor JSON, chaves fechadas): concorrência, timeout sem batimento, tentativas e esperas, disparos por volta |
| `pipeline_events` | espinha da automação: `ts`, `kind` (lista fechada), `severity` (`info`/`aviso`/`critico`), `message`, `routine_id`, `run_id`, `job_id`, `agent`, `detail_json` (redigido). Sem FK; triggers recusam `UPDATE` e `DELETE` de evento com menos de 90 dias |
| `jobs.routine_run_id` | disparo que criou o job (NULL = manual) |
| `jobs.heartbeat_at` | último batimento do runner enquanto o job roda |

Estados do disparo: `processando` → `pulado` | `so_aviso` | `concluido` | `falhou` | `aguardando` (job único) →
`concluido` | `falhou` | `cancelado`; nova tentativa nasce `pendente` e vira `processando` quando vence.

As tabelas antigas `schedules` e `alerts` (desenho de 01/12/2026, vazias e sem uso) são apagadas pelo `migrate()`
**só se vazias**; `alerts` antiga com dado vira `alerts_legacy_v1` (e `schedules` fica). `alerts` volta na fase 2
com outro formato. A fase 2 também recria `routines` (mesmos ids e colunas) para a CHECK aceitar `resumo_diario`.

## Alertas, canais e entregas (plano 09, fase 2)

| Tabela | Conteúdo |
| --- | --- |
| `alerts` | um alerta por transição: `fingerprint` (`<detector>:<chave>`), `source` (detector), `kind` (catálogo), `severity`, `state` (`aberto`/`reconhecido`/`resolvido`), `summary` (curto, redigido, sem segredo), `detail_json`, `count`, `oneshot` (evento único: nasce resolvido), `resolve_on_ack`, `first_at`, `last_at`, `resolved_at` + motivo, `acked_*`, `dismissed_*`, `last_notified_at` e `reminders` (reaviso), `routine_id`, `job_id`, `project` (slug), `agent`. Sem FK. Índice único parcial: um vivo por fingerprint |
| `channels` | `sininho` (id 1, semeado, não apaga nem desliga, único), `telegram`, `email`: `name`, `enabled` (externos nascem 0), `config_json` (não secreto), `secret_ref` (cofre). Segredo nunca |
| `deliveries` | um envio por alerta e canal (`UNIQUE(alert_id, channel_id)`): `state` (`pendente`/`enviada`/`falhou`/`pulada`), `round` (reaviso rearma a mesma linha), `attempts`, `next_attempt_at`, `claimed_at`/`claim_id` (reserva do enviador), `sent_at`, `error` (categoria fixa), `reason`. Cascata ao apagar o alerta |
| `notify_rules` | quando um alerta vai para quais canais: `severity`, `kind` (exato ou `x.*`), `routine_id`, `agent`, `project` (NULL = qualquer), `channels_json`, `enabled`; vence a mais específica |
| `alert_settings` | configuração dos alertas (chave/valor JSON, chaves fechadas, inválido = padrão): reaviso, silêncios, janelas e contas de cota, prazos, entrega. A faixa de cota e a de disco são a régua do usuário (`ui_settings.signal_thresholds`); a chave antiga `quota_faixa`, se existir no banco, é ignorada |
| `engine_state` | estado do motor: `tick_last_at` (último tick bem-sucedido) e cursores `cursor:pipeline_events`, `cursor:deploys`, `cursor:deploys_backup` (deploy sem backup recente), `cursor:project_changes` (nascem no fim do que já existe, na migração: o sininho começa vazio) |
| `deploys.env` | `homol`/`prod` (NULL = não informado: não gera alerta de publicação) |
| `deploys.commit_sha`, `deploys.job_id` | commit publicado (`[0-9a-f]{7,40}`, da linha `z-cockpit-deploy-commit:` do script; NULL = não informado) e o job que gravou (06/12/2026) |
| `git_state.main_commit` | commit de `refs/heads/main` lido localmente pelo coletor git (sem fetch); NULL = sem main ou ilegível (06/12/2026) |

## Conhecimento

| Tabela | Conteúdo |
| --- | --- |
| `decisions` | índice de ADR: caminho do markdown, título, data |
| `knowledge_docs` | índice do coletor `knowledge` (ADRs, `.docs/` recursivo, runbooks): `kind` (origem), `path`, `title`, `mtime`, `size`, `seen_at` e, nos nós de `.docs/`, o front matter do zk: `doc_id` (único por projeto, índice parcial), `doc_kind`, `summary`, `tags_json`, `parent_id`, `status`, `updated`, mais `tokens`, `sha256`, `issues_json` (até 10 problemas do `zk validate`) e `child_order` (06/12/2026) |
| `knowledge_sections` | mapa de seções (`##`, `###`) de cada doc de `.docs/`: `ord`, `anchor`, `title` (redigido), `level`, `bytes`, `tokens`; apaga em cascata com o doc |

Não guarda o texto. O arquivo versionado no repositório é a fonte; a rota `GET /api/knowledge/doc` lê o arquivo no pedido. Ver [conhecimento.md](conhecimento.md).

## Derivação (calculado na API, não gravado)

| Valor | Regra |
| --- | --- |
| `last_commit` | linha mais recente do coletor git |
| `uptime` | proporção de `checks.ok` na janela (24h/7d) |
| `tls_days_left` | `certs` mais recente por host |
| `rag.operation` | pior sinal entre deploy, uptime, backup, cert, quota, banco, segredo |
| `db.health` | pior sinal entre os bancos `sqlite` do projeto (ver [bancos.md](bancos.md)) |
| `vault.health` | pior sinal entre os segredos do projeto (ver [cofre.md](cofre.md)) |
| `db.growth_24h` | `size_bytes` atual menos o de 24h atrás |
| `next_milestone` | marco de `milestones` com `done_at` nulo e menor `due_at` |
| `rag.momentum` | pior entre commit e próxima ação (vazia: vermelho se ativo, amarelo se no parking lot) |
| `rag.level` | pior entre os dois eixos |
| `load` | ativos + aprovações + incidentes abertos + ativos sem próxima ação |

Nada disso é coluna. Se a regra mudar, o histórico continua válido.

## Retenção

| Dado | Retenção |
| --- | --- |
| `checks` | 30 dias (agregação diária depois) |
| `db_stats` | 30 dias detalhado; 1 ano com uma amostra por dia |
| `net_traffic` | 30 dias (1 linha por minuto por interface, ~43 mil linhas por interface); depois apaga |
| `net_samples` | 30 dias detalhado; 1 ano com uma amostra por dia por alvo (e pelo Tailscale) |
| `agent_runs` | 90 dias |
| `events` | permanente |
| `deploys`, `backups`, `quotas` | 1 ano |
| `secret_access` | 1 ano (prod); 180 dias (homol); 90 dias (dev) |
| `jobs` | 90 dias |
| `pipeline_events` | 90 dias (o banco recusa apagar antes; limpeza diária do `server.collect`) |
| `alerts` | até o Hil dispensar; dispensados apagados 90 dias depois (entregas em cascata), pela limpeza diária |
| `routine_runs` | acompanha a rotina (sem limpeza nesta fase) |
| `collect_requests` (`done`/`failed`), `git_state`, `collector_runs` | 30 dias |

Limpeza pelo `server.collect`, uma vez por dia, só com `DELETE ... WHERE ts < corte` (nunca amplo). Hoje aplicada a `checks`, `git_state`, `collector_runs`, `collect_requests`, `pipeline_events` e alertas dispensados (90 dias); `deploys`, `backups` e `quotas` (1 ano) ficam para depois.

### Tabelas dos coletores (tarefa 02)

| Tabela | Conteúdo |
| --- | --- |
| `git_state` | uma linha por projeto e coleta: `last_commit_at`, `dirty`, `ok`, `error` |
| `todo_state` | estado atual por projeto: checkboxes abertos e feitos, arquivos lidos e ignorados |
| `collector_runs` | cada execução de coletor: `ok`, `items`, `error` (ou avisos), `detail` JSON curto; sustenta `stale`/`unknown` |
| `project_links.internal` | 1 = link de rede interna, o coletor http aceita loopback/link-local |

`quotas.provider` é `<agente>:<unidade>` (`codex:tokens`); `window` é `daily`, `weekly`, `monthly` ou, do rate limiter, `1m` e `30m`.
Contas por provedor (coletor `ninerouter`, 06/12/2026): `<provedor>-<conta>:requests` (`openrouter-openrouter_hz:requests`),
`window` `daily`, `used` = requisições do dia UTC, `lim` = limite de `quota_contas` (padrão 1000). Linha com `used` e
`lim` nulos = conta que saiu (inativa): encerra a série e é ignorada por detectores e telas. O retrato de entrada
(`ninerouter-openrouter.json`, em `COCKPIT_HOST_SNAPSHOT_DIR`) não é gravado no banco; só o resultado vira linha de
`quotas` e de `collector_runs` (`detail`: `ativas`, `inativas`; nunca nomes).

## Backup

1. Cópia consistente: `sqlite3 cockpit.db ".backup '${COCKPIT_BACKUP_DIR}/z-cockpit-YYYYMMDD.db'"`
2. Diário, mantendo 7 dias.
3. O próprio cockpit mostra a idade do backup na visão Infra — inclusive o dele.
