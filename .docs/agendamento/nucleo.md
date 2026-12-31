---
id: cockpit.agendamento.nucleo
title: "Routines: how the clock and the gate behave"
summary: "Tick, rule gate, retries, concurrency, dispatch and the so_avisar notice: the behavior in force. Read before changing routines.py or gate.py."
kind: reference
tags: [agendamento, rotinas, portao]
parent: cockpit.agendamento
status: stable
updated: 2026-12-28
---

# Routines: how the clock and the gate behave

## Context

Behavior in force for the clock and the gate (Hil may change any rule). The design is in [desenho.md](desenho.md) and [regras-alertas.md](regras-alertas.md). The clock (`z-cockpit-tick`) is enabled; today only the three example routines exist.

## Code and tests

Code: `server/routines.py` (tick, firings, retries, events, defaults), `server/gate.py` (gate),
`server/cronexpr.py` (5-field cron), `server/routine_dispatch.py` (`despachar_tarefas` action),
`server/api_routines.py` (routes). Tests: `tests/blue|red/test_routines_*`, `test_despachar_tarefas_*`.
Contract in [api.md](../api.md), guarantees in [seguranca.md](../seguranca.md), tables in [modelo-dados.md](../modelo-dados.md).

## Rules in force

These apply today:

1. **"Up to 3 retries" = up to 3 new executions after the failure** (glossary: attempt = a new execution after
   a failure), with waits of 1, 5 and 30 min: at most 4 executions per firing. Global default `max_retries` and
   `retry_delays_min`; per routine, `max_retries` from 0 to 3 (0 = never retries).
2. **Idempotency belongs to the action type** (server catalog), not a field Hil ticks: `despachar_tarefas`,
   `resumo_diario`, `script_zcron` and `coletor` yes; `rodar_agente` no. A `deploy` or `restart_service` job never retries, whatever
   the action or configuration.
3. **Failure classification:** database-busy, timeout or connection exception = transient; text with quota/cota/
   "usage limit" = exhausted quota; exit 124, exit 75 (the script says it is incomplete), "timeout", "rate limit", 429 = transient; the rest = permanent
   (fails closed: when in doubt, do not retry).
4. **Timeout without heartbeat:** the heartbeat today belongs to the **runner** (a thread that writes `jobs.heartbeat_at` every
   minute while the process runs), not to the agent. It serves to catch a dead or stuck runner. The tick marks the
   firing `falhou`/`timeout` and writes `run.timeout`, but **does not kill the process** (there is no channel for that) and does not
   retry (the process may be alive). The runner's total duration cap per job type remains (agent by level,
   backup 3600 s, script growing per attempt: [operacao.md](operacao.md)): the 30 min default without heartbeat only matters for jobs longer than that. A heartbeat coming from the
   agent itself (wrapper contract) is left for later.
5. **Global concurrency** in the runner's `claim` (inside the transaction): default 1 `run_agent` and 2 scripts `running`,
   and never two jobs of the same agent (applies even if Hil raises the agent limit).
   The `runner` and `agent-runner` timers are the executors; merging them into the clock is pending and requires the "yes".
6. **Spreading firings (deviation from the design):** "spread over a few seconds" does not fit a 1-minute clock without
   the tick sleeping. A fixed offset in seconds per routine was tested and discarded: with the timer at second 0,
   it only delayed almost every routine by 1 minute. What actually spreads: the cap of firings per loop
   (`max_fires_per_tick`, default 10; the rest is left for the following minute, without discard) and the runner's global
   concurrency (jobs created together execute one at a time). The routine fires at the exact time of the trigger.
7. **After being stopped**, the routine fires once and jumps to the next time (without making up the missed ones); the
   `routine.due` event says there was a delay.
8. **Time zone:** each routine has its own (default `America/Sao_Paulo`); the cron and the daily limit use that zone. The
   `janela` (window) rule has its own `fuso`.
9. **A routine rule replaces the global one** of the same type; a disabled rule does not count (the global one applies again).
   Without an `aprovacao` rule = `automatica_por_permissao`; without a `pausa_por_falha` rule = pause after 3 final failures.
10. **`sensivel`** applies to the routine (name and description) and, at dispatch, to each task: `bloquear` skips even
    with `allow_sensitive` in the permission; `pedir_aprovacao` creates `requested`. Without the rule, the agent's permission applies
    (as before). The word list is the one in `run_grants`.
11. **An agent without a current permission never receives a job from the routine**, not even with `sempre_humana`/`pedir_aprovacao`.
12. **`uma_por_vez`** looks at open firings and jobs created by the routine (`jobs.routine_run_id`).
13. **Deleting a routine is a soft delete:** firings and events remain; the name becomes free.
14. **`pipeline_events`:** no FK, `UPDATE` always refused and `DELETE` refused before 90 days (retention
    may delete); detail redacted by key and by value, up to 4000 characters.
15. **`evento` trigger** and the actions `rodar_agente` and `script_zcron` are in use. `coletor` is only modeled
    (parameter schema in the catalog) and refused by the API; if it shows up in the database, the gate skips.
16. **Dispatch `requested_by`:** `rotina:<nome>` (it used to be `cron`); `task_events.actor` likewise, `source = "rotina"`.
    The pause for 3 agent failures became the event `dispatch.agent_paused` (before, it went to `events`).
17. **Database busy in the middle of the tick:** a firing the gate has not yet decided goes back to the queue (`pendente`), without
    counting as a failure; one that already passed the gate and was abandoned is closed as failed, without repeating.
18. **The dispatch result** in `routine_runs.result_json` is compact: jobs created, and skipped ones counted by reason.
19. **Old tables:** `migrate()` deletes `alerts` (old format, with `schedule_id`) and `schedules` only if
    they are empty (production: 0 rows). The planned routes `GET /api/schedules` left the plan.

## Notice without executing (so_avisar) and examples

1. **`so_avisar` generates a visible alert (`rotina.aviso`).** The rule accepts `severidade` (`info|aviso|critico`, default
   `aviso`; the old rule `{}` counts as `aviso`). The `routine.notice` event carries the severity. The detector is
   **state**-based: alive = active routine (not deleted, enabled, not paused) with an effective `so_avisar` and whose **last
   firing decided by the gate** was `so_avisar`; severity = that of the rule; fingerprint `rotina.aviso:<id>`; summary
   = `<nome>: <descrição>` (name: description, redacted, one line). It **resolves** when the routine is paused, disabled or deleted, the
   rule is removed or disabled, or the last decided firing was not `so_avisar` (e.g. it skipped because of the window); going back to only
   notifying opens a new row. Changing the rule's severity is a transition (resolves and opens another). Re-notification, channels and dedupe
   are the engine's: `info` stays only in the history and the daily summary, `aviso` in the bell (re-notify 24 h), `critico` in the
   bell + Telegram (re-notify 4 h). Why state and not event: a new cursor would be born at the end of the event log and the
   first notice after the update would be lost; and an event forged into the log does not open an alert.
   **"Ciente" (Acknowledge) (decision, Hil may change):** as with other alerts, "Ciente" stops re-notification and the alert stays
   `reconhecido` while the routine keeps only notifying; subsequent firings **do not** reopen or re-notify. If
   Hil wants a "daily reminder" (each firing after "Ciente" reopens), it is a small change in the engine.
2. **Examples:** `python -m server.routines_cli seed-examples` creates `exemplo-info`, `exemplo-aviso` and
   `exemplo-critico` (`so_avisar` with the severity of the name; description starting with "Exemplo:"), `created_by =
   seed:exemplos`, event `seed.examples`. **Deviation:** the name cannot start with "Exemplo:" because the routine name rule
   (`[a-z0-9][a-z0-9_-]{1,59}`) does not accept uppercase, spaces or `:`, and loosening it would change the API; the
   "Exemplo:" is in the description, which appears in the alert. Trigger: daily cron at the time of now + 5 min (São
   Paulo time zone): the first firing comes within minutes or, if the clock is not yet enabled, on the first tick (after being stopped, it fires once and jumps), and then every 24 h. Action `resumo_diario` (fixed script, no agent,
   idempotent), which the rule prevents from running: if Hil removes the rule, the worst case is one extra daily summary (never
   an agent job, hence not `despachar_tarefas`). They are born disabled, receive the rule and only then are enabled.
   Idempotent; a name taken by someone else's routine is never touched; an example Hil disabled is not re-enabled.
   `remove-examples` deletes (soft delete) only those with `created_by = seed:exemplos`. The three examples are created and enabled in production.
