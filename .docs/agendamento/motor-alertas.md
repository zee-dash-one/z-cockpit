---
id: cockpit.agendamento.motor-alertas
title: "Alerts: engine, detectors and deliveries"
summary: "Where each step runs, detectors, re-notification, silence, quota, disk, deploys and the per-account OpenRouter collector: the behavior in force. Read when touching alerts.py or notify.py."
kind: reference
tags: [agendamento, alertas, canais]
parent: cockpit.agendamento
status: stable
updated: 2026-12-29
---

# Alerts: engine, detectors and deliveries

## Context

Behavior in force for alerts, channels and deliveries, including Telegram and e-mail (channels are born disabled). The delivery step (`z-cockpit-notify`) is enabled.

## Code, execution and detectors

Code: `server/alerts.py` (engine, catalog, configuration, channels, rules, summary), `server/alert_detectors.py`
(detector registry), `server/notify.py` (delivery step), `server/api_alerts.py` (routes). Tests:
`tests/blue/test_alerts_blue.py`, `tests/red/test_alerts_attack.py`. Contract in [api.md](../api.md), guarantees in
[seguranca.md](../seguranca.md), tables in [modelo-dados.md](../modelo-dados.md).

**What runs where:** the tick (no network, no vault) writes the heartbeat (`engine_state.tick_last_at`), runs the
detectors, applies the transitions, writes the `pendente` deliveries and the re-notifications. The step `python -m server.notify
--deliver` (own timer, second 30) checks the clock, sends with a timeout and writes the result. The "test channel" route
only enqueues.

**Implemented detectors** (`GET /api/alerts/catalog`): routine failed (only final failure, `run.failed` with
`nova_tentativa: false`; resolves on `run.succeeded`), routine paused by the gate, clock stopped, job awaiting
approval, homol/prod publication (`deploys` with `env` and `project_changes` of homol/prod), task in danger (three
cases), vault broker down (reason `broker_fora` written by the `vault` collector), vault locked with a routine that needs
it (the action's `uses_vault` flag; no action uses it today, so it never fires), overdue backup and certificate
(`derive.py` and the user's threshold bands), service and container down (last `infra_samples` and detail from the `docker` collector; a container stopped with exit 0, such as the on-demand `zlab-box`, goes to `stopped` and does not alert, only an exit other than 0 or a restart count as `down`),
agent quota, serial failing login (`login_attempts`) and overdue news triage round (`triagem.rodada_atrasada`: mirrors each open
`[TR-...` alert event of `preparo-urbano`; the deadline and the resolution belong to that project) and Huggin Radar (`radar`: weekly levels and the monthly
top five, both one-off, read from the file the project writes; a missing, broken or older than 36 h file sends nothing).

**Not implemented** (reason also in the catalog): unusual vault access (no definition of "unusual" and no source).

## Rules in force

These apply today (Hil may change any of them):

1. **One alert per transition; a severity change is a transition:** the same fingerprint going from `aviso` (warning) to `critico` (critical)
   resolves the warning one ("mudou para critico") and opens a new one. A repeated event occurrence adds to `count`; the state
   observed again only updates `last_at`.
2. **A one-off event** (publication completed, daily summary, channel test) is born `resolvido` (resolved) and is still
   delivered; it does not count as open.
3. **Re-notification** rearms the same delivery (`round` + 1) when the deadline of the severity or type passes; the bell only
   marks the round. There is no escalation: a channel registered later does not enter an already open alert.
4. **Dismissing** a live alert silences it (pending deliveries skipped) and keeps it alive so it does not reopen every minute;
   it resolves when the condition ends. Deleted 90 days after being dismissed.
5. **Night silence postpones** (the delivery stays `pendente` with `next_attempt_at` at the end of the silence, without spending
   an attempt) instead of discarding; if the alert is acknowledged or resolved before, the delivery is skipped. Temporary
   silence by type or routine **skips** external deliveries (the bell continues), up to 24 h.
6. **Resolved before sending:** a pending delivery of a resolved alert is skipped (except a one-off event).
7. **Clock stopped:** the tick records the last successful tick; what checks it is the delivery step (another process and
   timer) and also the tick itself (which can only resolve). A tick that never ran does not alert (timer not installed).
8. **Quota:** only the user's yardstick applies (`thresholds.quota`); windows per provider in `quota_alert_windows`.
9. **OpenRouter per account (minimal registration):** `quota_contas = {"openrouter": {"unidade": "requests",
   "contas": [{"nome": "a", "limite": 1000}, {"nome": "b", "limite": 1000}]}}` and one `quotas` row per account with
   provider `openrouter-<conta>:requests` (fits the collector's regex), window `daily`. The `ninerouter` collector
   writes these rows (see the item about the source, below). **Every active account alerts**, whether or not it is registered: the
   limit is the one from `quota_contas` if present, otherwise 1000. The total `openrouter:requests` does not alert.
10. **Serial login:** 10 failures in 15 min (proposal, configurable), `critico`, resolves only with the "Ciente" (Acknowledge); the summary
    carries the number of failures and of IPs, never the attempted user.
11. **Task in danger:** "for N days" is measured by `tasks.updated_at` (last change): 3 days for high priority without an
    owner, 7 for a stalled in-progress one and for a stalled dependency (proposal, configurable).
12. **Daily summary** is the `resumo_diario` action (fixed script, no agent): writes a one-off `info` alert with
    sections (open info/warning alerts, those resolved today, jobs in 24 h, tasks, quota, changes of the day) and delivers
    to the channels in `resumo_diario.canais`. One per local day; the time (7am) is the routine's cron, which Hil creates.
13. **Tick ok** = the routines loop did not get stuck on a busy database; only then is the heartbeat written.

## OpenRouter per account: source and collector

**Implemented; the exporter is not installed yet.** The real usage is in the
9router (container `9router`, database `db/data.sqlite` of the volume `9router-data`, only root reads). Decision: only
OpenRouter and only **active** accounts (`providerConnections.isActive`); an account activated later enters on its own; other
providers stay out (list `PROVIDERS` in `server/collectors/ninerouter.py` and in the exporter, easy to extend).
- **Exporter** `deploy/bin/ninerouter-usage-export.py` (root, 5 min, no network; unit
  `z-cockpit-ninerouter-export.*`): counts rows of `usageHistory` with `provider='openrouter'` and status `ok` or
  `success`, per account and **UTC day** (same cut as OpenRouter), today + 6 days, and writes
  `/opt/data/z-cockpit/host/ninerouter-openrouter.json` (`{v, generated_at, provider, accounts:[{name, active,
  today, days}]}`; `0640 zcockpit`, atomic). A failure (missing/corrupted database, no account) does not touch the previous JSON.
- **Collector** `ninerouter` (5 min; stale badge at 15 min): validates size (64 KB), strict schema and age
  (`generated_at` up to 15 min; old = `unavailable`). Writes to `quotas` `openrouter-<conta em minúsculas>:requests` (account name in lowercase),
  window `daily`, `used` = today's requests (current UTC day; if the day turned since the file, the count of the
  new day applies, missing = 0) and `lim` = the limit from the `quota_contas` registration (default **1000**). An inactive account generates no
  row; if one already existed, a "closed" row is written (null `used`/`lim`) that the detectors and screens
  ignore, and the alert resolves. The account name in the registration is the 9router name in lowercase (e.g.
  `openrouter_main`); a name that does not fit the registration rule (24 characters) is skipped with a warning.
- **Alert:** `detect_quota` only changed to accept an active unregistered account for the providers in
  `AUTO_ACCOUNT_PROVIDERS` (`openrouter`); the threshold bands come from the yardstick `thresholds.quota`, which Hil adjusts (never fixed in code). The other
  providers remain as before.

## Quota, disk and deploys

1. **Single quota yardstick:** the `cota` detector reads `thresholds.quota` (`warn_pct`, `danger_pct`, `enabled`; same
   edges as the panel: yellow = warning, red = critico). `quota_faixa` left `alert_settings` (writing it gives 422;
   an old row is ignored). Windows per provider (`quota_alert_windows`) and the per-account OpenRouter exception
   (`quota_contas`) remain. The adjustment Hil makes in **Configuração** (Settings) applies.
2. **Disk:** `disk` signal on the user's yardstick (`warn_pct` 80, `danger_pct` 90, `enabled`; 0 to 100). The collection already
   existed: the `infra` collector writes `disks_json` with the usage of `system` (/), `docker` (/var/lib/docker) and `data`
   (/data) from the zlab-dashboard snapshot; no new collector. Detector `disco.enchendo` (warning on yellow, critico on
   red), one per disk, up to 32; `infra` collector not `ok` or disk `null` = keep.
3. **Deploys with environment and commit:** the runner writes `deploys` (project, `env`, `commit_sha`, `ok`, `ts`, `job_id`,
   `source = job`) when a `deploy` job finishes (done, failed or abandoned). Project and environment come from the allowlist **target**
   in the object form `{"script": "/caminho", "project": "<slug>", "env": "homol|prod"}` (the old form, just the
   script, still works for executing, but does not record and leaves an event). The commit comes from the line
   `z-cockpit-deploy-commit: <sha>` printed by the script (the last one wins; strict format). The git collector now
   writes `git_state.main_commit` (local ref `refs/heads/main`, without fetch). Detectors: **main ahead of prod**
   (`git.main_a_frente_de_prod`, info, only in the daily summary; "different" counts as "ahead", because without git in the tick
   there is no way to know whether it is an ancestor) and **deploy without recent backup** (`deploy.sem_backup`, warning; only deploys to
   **prod**; the backup considered is the last one with `ts` up to the deploy time, service with the same name as the project, against
   the warning of `thresholds.backup`; a project with no registered backup does not alert; it resolves when the current backup
   signal goes back to green or the backup yardstick is turned off).
   Today there is no deploy script and no registered `deploy` target, so nothing is recorded yet.
