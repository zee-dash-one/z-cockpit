---
id: cockpit.modelo-dados.rotinas-alertas
title: "Modelo de dados: rotinas, alertas, canais e entregas"
summary: "Tabelas do agendamento v2: rotinas, portão, eventos (fase 1), alertas, canais e entregas (fase 2). Leia ao mexer em rotinas ou avisos."
kind: reference
tags: [modelo-dados, rotinas, alertas, canais]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-22
---

# Modelo de dados: rotinas, alertas, canais e entregas

## Contexto

Tabelas do plano 09 (agendamento v2): fase 1 (rotinas, portão, eventos) e fase 2 (alertas, canais, entregas). Desenho em [agendamento.md](../agendamento.md); regras em `server/routines.py` e `server/gate.py`.

## Rotinas, portão e eventos (plano 09, fase 1)

Desenho em [agendamento.md](../agendamento.md); regras em `server/routines.py` e `server/gate.py`.

| Tabela | Conteúdo |
| --- | --- |
| `routines` | a rotina: `name` (único entre as não apagadas), `owner` (`servidor` ou agente), gatilho (`trigger_kind` `cron`/`intervalo`/`evento`, `trigger_expr`, `timezone`), ação (`action_kind` da lista fechada, `action_params_json` validado), `enabled`, pausa (`paused_at`, `paused_by` = hil ou `portão`, `paused_reason`), `fail_streak`, `next_due_at` (UTC), `last_due_at`, `max_retries`, `retry_delays_json`, `heartbeat_timeout_min` (NULL = padrão global), `deleted_at` (soft delete) |
| `routine_runs` | cada disparo ou nova tentativa: `scheduled_for`, `attempt` (1 = disparo, 2–4 = tentativas), `state`, `decision` do portão + `reason`, `failure_kind`, `job_id` (ação de job único), `not_before` (tentativa agendada), `local_day` e `counted` (limite do dia), `result_json`. `UNIQUE(routine_id, scheduled_for, attempt)` |
| `gate_rules` | regras de execução: `routine_id` (NULL = global), `kind`, `params_json`, `enabled`; uma por tipo e escopo (`UNIQUE(COALESCE(routine_id, 0), kind)`) |
| `routine_settings` | padrões globais (chave/valor JSON, chaves fechadas): concorrência, timeout sem batimento, tentativas e esperas, disparos por volta |
| `pipeline_events` | espinha da automação: `ts`, `kind` (lista fechada; a gestão dos docs grava `knowledge.change.proposed|approved|rejected|expired|applied|failed`, sem conteúdo), `severity` (`info`/`aviso`/`critico`), `message`, `routine_id`, `run_id`, `job_id`, `agent`, `detail_json` (redigido). Sem FK; triggers recusam `UPDATE` e `DELETE` de evento com menos de 90 dias |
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
| `alerts` | um alerta por transição: `fingerprint` (`<detector>:<chave>`), `source` (detector), `kind` (catálogo), `severity`, `state` (`aberto`/`reconhecido`/`resolvido`), `summary` (curto, redigido, sem segredo), `detail_json`, `count`, `oneshot` (evento único: nasce resolvido), `resolve_on_ack`, `first_at`, `last_at`, `resolved_at` + motivo, `acked_*`, `dismissed_*`, `last_notified_at` e `reminders` (reaviso), `routine_id`, `job_id`, `project` (slug), `agent`, `task_id` (tarefa aberta por "Chamar agente"). Sem FK. Índice único parcial: um vivo por fingerprint |
| `channels` | `sininho` (id 1, semeado, não apaga nem desliga, único), `telegram`, `email`: `name`, `enabled` (externos nascem 0), `config_json` (não secreto), `secret_ref` (cofre). Segredo nunca |
| `deliveries` | um envio por alerta e canal (`UNIQUE(alert_id, channel_id)`): `state` (`pendente`/`enviada`/`falhou`/`pulada`), `round` (reaviso rearma a mesma linha), `attempts`, `next_attempt_at`, `claimed_at`/`claim_id` (reserva do enviador), `sent_at`, `error` (categoria fixa), `reason`. Cascata ao apagar o alerta |
| `notify_rules` | quando um alerta vai para quais canais: `severity`, `kind` (exato ou `x.*`), `routine_id`, `agent`, `project` (NULL = qualquer), `channels_json`, `enabled`; vence a mais específica |
| `alert_settings` | configuração dos alertas (chave/valor JSON, chaves fechadas, inválido = padrão): reaviso, silêncios, janelas e contas de cota, prazos, entrega. A faixa de cota e a de disco são a régua do usuário (`ui_settings.signal_thresholds`); a chave antiga `quota_faixa`, se existir no banco, é ignorada |
| `engine_state` | estado do motor: `tick_last_at` (último tick bem-sucedido) e cursores `cursor:pipeline_events`, `cursor:deploys`, `cursor:deploys_backup` (deploy sem backup recente), `cursor:project_changes` (nascem no fim do que já existe, na migração: o sininho começa vazio) |
| `deploys.env` | `homol`/`prod` (NULL = não informado: não gera alerta de publicação) |
| `deploys.commit_sha`, `deploys.job_id` | commit publicado (`[0-9a-f]{7,40}`, da linha `z-cockpit-deploy-commit:` do script; NULL = não informado) e o job que gravou (06/12/2026) |
| `git_state.main_commit` | commit de `refs/heads/main` lido localmente pelo coletor git (sem fetch); NULL = sem main ou ilegível (06/12/2026) |
