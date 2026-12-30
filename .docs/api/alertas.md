---
id: cockpit.api.alertas
title: "API: alerts, channels, deliveries and notify rules"
summary: "Reading and writing alerts, notification channels, deliveries and rules (plan 09, phase 2). Read when changing an alert or channel through the API."
kind: reference
tags: [api, alertas, canais, entregas, agendamento]
parent: cockpit.api
status: stable
updated: 2026-12-29
---

# API: alerts, channels, deliveries and notify rules

> **TL;DR:** A single section with reading (agents read) and writing (only `hil` with a local session). Use `--toc` to find the route.

## Context

An alert is born from a detector on a transition; delivery to the outside belongs to the `server.notify --deliver` step. Design in [agendamento/motor-alertas.md](../agendamento/motor-alertas.md). Part of the API reference: index in [api.md](../api.md).

## Alerts, channels, deliveries and notify rules (plan 09, phase 2)

Design in [agendamento/motor-alertas.md](../agendamento/motor-alertas.md). An alert is born from a **detector**
(inside the tick, without network) on a **transition**; delivery to the outside belongs to the `python -m server.notify --deliver` step.

**Reading** (follows `COCKPIT_AUTH_READS`; agents read):

| Route | Returns |
| --- | --- |
| `GET /api/alerts?state=&severity=&kind=&include_dismissed=false&before_id=&limit=100` | `alerts` (newest first; `state=vivos` = open + acknowledged; dismissed only with `include_dismissed=true`), `live_counts` (`"aberto:aviso": n`...), `clock` (the same as in `/api/routines/status`) |
| `GET /api/alerts/{id}` | alert + `deliveries` |
| `GET /api/alerts/catalog` | `kinds` (title, `oneshot`, `resolve_on_ack`, default channels per severity), `detectors` (name, types, mode `evento`/`estado` (event/state), where it runs), `not_implemented` (with the reason) |
| `GET /api/alerts/settings` | `effective` and `defaults` of the configuration (below) |
| `GET /api/alert-channels` | channels: `id`, `kind` (`sininho`, `telegram`, `email`), `name`, `enabled`, `config` (only non-secret fields), `secret_ref` (`z-vault://...` or `z-file://...` reference, never the secret) |
| `GET /api/alert-deliveries?alert_id=&channel_id=&state=&limit=` | deliveries: `state` (`pendente`, `enviada`, `falhou`, `pulada`), `round` (1 = alert, 2.. = reminders), `attempts`, `next_attempt_at`, `sent_at`, `error` (fixed category), `reason` (why it was skipped or postponed) |
| `GET /api/notify-rules` | notify rules |

Alert: `id`, `fingerprint`, `source` (detector), `kind`, `title`, `severity` (`info`, `aviso`, `critico`), `state`
(`aberto`, `reconhecido`, `resolvido`), `summary` (Portuguese, short, no secrets), `detail`, `count`, `oneshot`
(one-off event: born resolved and is delivered), `first_at`, `last_at`, `resolved_at`, `resolved_reason`, `acked_at`,
`acked_by`, `dismissed_at`, `dismissed_by`, `last_notified_at`, `reminders`, `routine_id`, `job_id`, `project`, `agent`, `task_id`.

**Writing**: all only for the human `hil` with an own `local` session, **including "Ciente" (Acknowledge) and dismiss** (agent,
another human, `stub` and borrowed session **403**; without a session **401**; `Origin` of another host **403**). Strict
body, up to 16 KB (**413**), **422** with `detail = [{"field", "message"}]` in Portuguese.

| Route | Does |
| --- | --- |
| `POST /api/alerts/{id}/ack` | "Ciente": `aberto → reconhecido` (a `resolve_on_ack` type, such as security, goes to `resolvido`); stops the reminder and skips the deliveries still pending. Already resolved: **409** |
| `POST /api/alerts/{id}/dismiss` | disappears from the bell; pending deliveries become `pulada`. If the condition continues, the alert stays live and silent (it does not reopen every minute) and resolves when the condition ends. Deleted 90 days later |
| `POST /api/alerts/{id}/task` | "Chamar agente" (Call agent): opens a task with the alert text, or returns the already linked task if it was not discarded. An alert without a project becomes a server task; with a registered project, a task of that project. Response: `created`, `alert`, `task`. Does not dispatch and does not restart anything. Nonexistent alert: **404** |
| `POST /api/alert-channels` (201) | `{"kind": "telegram", "name": "meu-telegram", "config": {"chat_id": "-100123"}, "secret_ref": "z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN"}` or e-mail with `config {para, de, smtp_host, smtp_porta, smtp_usuario, tls: ssl|starttls}`. Born **disabled** (`enabled` in the body: 422). A value that looks like a secret in any field: 422 without echoing the value |
| `PATCH /api/alert-channels/{id}` | `name`, `config`, `secret_ref`, `enabled`. Disabling skips the channel's pending deliveries. The bell cannot be edited (422) |
| `POST /api/alert-channels/{id}/test` (202) | queues a test message only for that channel (even if disabled). The route does not open the network: sending belongs to the delivery step |
| `POST /api/notify-rules` (201) · `PATCH /api/notify-rules/{id}` · `DELETE /api/notify-rules/{id}` | `{"name": "", "severity": null, "kind": "cota.*", "routine_id": null, "agent": null, "project": null, "channels": [1, 2], "enabled": true}`. `channels` required (`[]` = history only). `kind` exact from the catalog or prefix `x.*` |
| `PUT /api/alerts/settings` | one or more keys (each one whole): see table |

Notify rule: severity, type, routine, agent and project must match (`null` = any); the most specific wins
(tie: lowest id). Without a matching rule, the default applies: `info` no channel (history and summary), `aviso` bell,
`critico` bell + Telegram; publication to prod completed and homol (staging) failed: bell + Telegram; daily summary: the
channels of `resumo_diario.canais`. The set of channels is fixed **when the alert opens**: the reminder rearms only those
deliveries (no escalation to another channel).

| `alert_settings` key | Default | What it is |
| --- | --- | --- |
| `reaviso` | `{"aviso": 24, "critico": 4, "por_tipo": {}}` | hours between reminders while open (1..168 or `null` = never); `por_tipo` overrides the severity. `info` never |
| `silencio_noturno` | `{"ligado": true, "inicio": "22:00", "fim": "06:00", "fuso": "America/Sao_Paulo", "canais": ["telegram"]}` | on these channels, only `critico` goes out; the rest is postponed to the end of quiet hours |
| `silencios` | `{"itens": []}` | `[{"tipo" OU "rotina_id", "ate"}]` (OU = or): external channels skipped until `ate`, **at most 24 h** from now (safety; a tampered database with more than that is ignored) |
| `resumo_diario` | `{"canais": ["sininho", "email"]}` | channel types of the summary |
| `quota_alert_windows` | `{"padrao": ["weekly", "monthly"], "por_provedor": {"openrouter": ["daily"]}}` | quota windows that alert, per provider (1m and 30m never). The **threshold band** is the user's scale (`/api/settings/thresholds`, `quota` signal): alerts have no band of their own (the `quota_faixa` key was removed on 2026-12-06: sending it gives 422 "campo desconhecido" (unknown field); an old row in the database is ignored) |
| `quota_contas` | `{"provedores": {}}` | accounts per provider: `{"openrouter": {"unidade": "requests", "contas": [{"nome": "a", "limite": 1000}]}}`; the account's `quotas` row is `openrouter-a:requests`. What writes the rows is the `ninerouter` collector (one per **active** 9router account, name in lowercase, limit from the registration or 1000); an active account outside the registration also alerts, with the limit the collector wrote. An account that stops being active receives a "closed" row (`used` and `lim` null), which `/api/infra` and `/api/agents/overview` omit |
| `tarefas` | `{"alta_sem_responsavel_dias": 3, "em_andamento_parada_dias": 7, "bloqueada_parada_dias": 7}` | deadlines for "tarefa em danger" (task in danger) |
| `prazos` | `{"aprovacao_horas": 4, "relogio_parado_min": 5, "login_falhas": 10, "login_janela_min": 15}` | job waiting for approval, stopped clock, repeated failed logins |
| `entrega` | `{"max_tentativas": 3, "esperas_min": [1, 5, 30], "timeout_s": 10, "insistir_h": 24, "lote": 20, "link_base": null}` | sending; `insistir_h` (0 to 72, 0 = off): when the message never left (network down, vault closed), keep trying at the last wait for up to these hours; `link_base` (https, without query) builds the "abrir no cockpit" (open in the cockpit) link of the messages |

Detectors and types added on 2026-12-06 (closing the gaps of phases 1 and 2):

| Type | Severity | Opens when | Resolves when |
| --- | --- | --- | --- |
| `rotina.aviso` | that of the `so_avisar` rule | active routine with an effective `so_avisar` whose last decided trigger was `so_avisar` | the routine is paused, disabled or deleted, the rule is removed or disabled, or the last decided trigger was not `so_avisar` (e.g. skipped because of the window) |
| `disco.enchendo` | aviso (yellow) / critico (red) | disk of the last host snapshot (`infra_samples.disks_json`) in the `thresholds.disk` band | goes back below aviso (`infra` collector without data or `null` disk: keeps it) |
| `git.main_a_frente_de_prod` | info (history and summary only) | `git_state.main_commit` different from the `deploys.commit_sha` of the last ok deploy to prod | published (same commit; short x long by prefix). Without a prod commit or with git stopped: keeps it |
| `deploy.sem_backup` | aviso | new deploy to prod and the last backup of the service with the same name **up to the time of the deploy** is empty or beyond the aviso level of `thresholds.backup` | current backup signal green or `backup` scale disabled. A project without a registered backup does not alert |
| `triagem.rodada_atrasada` | aviso (critico if the event is `critical`) | open event (`events`, `kind=alert`) of project `preparo-urbano` whose body starts with `[TR-`; one alert per event. Added on 2026-12-29 | the event gets `resolved_at` (`POST /api/events/{id}/resolve`) |
| `radar.semana` | aviso (critico with a red or disabled model) | one-off per closed week, read from `/opt/data/huggin-radar/weekly.json`: models without an answer for 1 (yellow), 2 (orange), 3 (red) and 4 or more weeks (disabled). Bell, Telegram and e-mail. Added on 2026-12-30 | one-off |
| `radar.mensal` | info | one-off per month, same file: five best free models of each measured ranking. E-mail only; waits until an e-mail channel is enabled. Added on 2026-12-30 | one-off |

The link of external messages is `<link_base>#/notificacoes?alerta=<id>`: **it only opens the screen**. There is no token in the URL,
no GET changes state and "Ciente" requires logging into the cockpit (hil's local session).
