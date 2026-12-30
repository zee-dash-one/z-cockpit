---
id: cockpit.seguranca.rotinas-alertas
title: "Security: routines, gate, alerts and deliveries"
summary: "Security rules for routines and the gate (phase 1), alerts, channels and deliveries (phase 2) and gaps closed on 2026-12-06. Read when touching routines, alert rules or channels."
kind: reference
tags: [seguranca, rotinas, alertas, canais]
parent: cockpit.seguranca
status: stable
updated: 2026-12-28
---

# Security: routines, gate, alerts and deliveries

## Context

Security of scheduling v2 (plan 09): who creates routines, the rule gate, alerts, channels and deliveries, and the gaps closed on 2026-12-06. The design is in [agendamento.md](../agendamento.md). Jobs in [execucao.md](execucao.md).

## Routines and gate (plan 09, phase 1; replaces the task cron)

The old `server/task_cron.py` became the `despachar_tarefas` action (`server/routine_dispatch.py`), fired by a
routine on the single clock `python -m server.routines --tick` (timer `z-cockpit-tick`, installed and enabled; the
`z-cockpit-task-cron.*` units were removed from the repo). Guarantees:

- **The routine never executes.** The tick only reads and writes SQLite (no network, no agent, no subprocess; the unit has
  `PrivateNetwork=yes`, `/run/z-vault` inaccessible and runs as `zcockpit`). Jobs go out through the same path as
  manual dispatch (`build_dispatch` + `create_dispatch_job`); what executes is the runner.
- **Closed vocabulary.** An action is a type from the server's list (`despachar_tarefas`; `rodar_agente`, `script_zcron`
  and `coletor` only modeled and refused), with strict parameters; never a free-text command. The database CHECK
  also blocks an action or trigger outside the list. An action, parameter or rule tampered with in the database closes the gate
  (firing `pulou` (skipped), with the reason); an invalid trigger in the database pauses the routine.
- **Permission is not reevaluated elsewhere.** An agent without a current permission never receives a job, not even `requested`,
  nor with `aprovacao: sempre_humana` or `sensivel: pedir_aprovacao` (`create_dispatch_job(require_grant=True,
  force_requested=...)`). Tier, repository, sensitive tasks and daily limit remain those of the permission.
- **Writing** routines, rules and defaults: only `hil` with an own `local` session (same dependency as `run-grant`,
  `local_owner_dependency`). An agent reads routines and events, never creates or changes them; there is no route that writes events.
- **Two ticks at the same time** do not duplicate: claim in a short `BEGIN IMMEDIATE` transaction, compare-and-set
  on `next_due_at` and `UNIQUE(routine_id, scheduled_for, attempt)`. Database busy: the tick exits cleanly (`busy`); a firing the
  gate has not yet decided goes back to the queue, without counting as a failure. A firing abandoned in `processando` for more than
  10 min: without a gate decision it goes back to the queue; with a decision it is closed as failed (the action may have run; it is
  not repeated).
- **After being stopped**, each routine fires only once and jumps to the next time (no burst).
- **`pipeline_events` is append only:** no FK; a trigger refuses every `UPDATE` and every `DELETE` of an event less
  than 90 days old (only retention deletes). `message` and `detail_json` go through `redact()` and key masking
  (token, password, senha, secret, api_key, authorization, cookie, credential...), with size and depth
  limits.
- **Retries:** only transient failures, only idempotent actions, up to 3 (waits of 1, 5 and 30 min, configurable),
  each one going through the gate again and counting toward the daily limit. A `deploy` or `restart_service` job **never**
  retries on its own, whatever the configuration. Exhausted quota, permanent failure and timeout without heartbeat do not
  repeat. N consecutive final failures (default 3) pause the routine; only hil resumes it.
- **Global concurrency** in the runner (`claim`, inside the transaction): default 1 agent job and 2 scripts, and never
  two jobs of the same agent; the rest wait `approved`. An invalid value in `routine_settings` falls back to the code default.

## Alerts, channels and deliveries (plan 09, phase 2)

- **A channel secret is never in the database.** `channels` stores only `secret_ref` (`z-vault://<ns>/<env>/<CHAVE>`, closed
  regex) and non-secret `config` validated by type (chat_id, addresses, SMTP host). An extra field or a value that looks like a
  secret (bot token, private key...) in any field: 422, without echoing the value. The secret is fetched from the vault
  **by reference, at send time**, only by the step `python -m server.notify --deliver`; it is never stored, logged,
  put in an event, alert or response.
- **Secret in a file (`z-file://<ns>/<env>/<CHAVE>`).** The vault locks after 15 min, so automatic messages would fail. Reads
  `/etc/z-cockpit/channel-secrets/<ns>.<env>.<CHAVE>`: regular file, no symlink, owned by `zcockpit`, `0400`; otherwise refused.
  Trade-off: readable by `zcockpit` or root without the passphrase; use only for channels.
- **A delivery error is a fixed category** (`telegram: HTTP 401`, `telegram: falha de rede`, `email: autenticação
  recusada`, `cofre trancado`...), never the exception text (the Telegram API URL contains the token); it still goes
  through `redact` and the explicit replacement of the secret's value. A red test sweeps all tables, the log and all reads
  with a sentinel secret.
- **Network only outside the tick.** The tick (no network, no vault) runs the detectors and writes `pendente` deliveries; what sends
  is the delivery step (own unit `z-cockpit-notify`, installed and enabled). The "test channel" route only enqueues (202): the
  HTTP process stays without network (`IPAddressDeny=any`) and no handler sends.
- **External channels are born disabled**; the bell always exists (seeded by the migration), cannot be deleted or disabled
  (database triggers) and is unique.
- **"Ciente" (Acknowledge), "Chamar agente" (Call agent) and dismiss require the same local hil session (decision).** Question: could hil
  acknowledge with any valid session? Answer: no. A loaned session (`grant-session`) is an agent with hil's cookie; with
  "any session", that agent could acknowledge or dismiss the alert about its own failure (or about a serial login)
  and silence the re-notification and the other channels. Acknowledging is a silencing action, so it follows the stricter rule. Agent,
  other human, `stub` and loaned session: 403; no session: 401; CSRF (Origin from another host or missing): 403.
- **The "Ciente" link in messages only opens the screen** (`<link_base>#/notificacoes?alerta=<id>`): no token in the URL, no
  GET that changes state; acknowledging requires signing in to the cockpit.
- **No escalation:** the alert's channels are fixed when it opens; re-notification rearms the same deliveries
  (`UNIQUE(alert_id, channel_id)`); an acknowledged alert does not re-notify or use another channel.
- **No duplicate sending:** one delivery per pair in the database; the sender reserves the round (compare-and-set on
  `claim_id`, 5 min reservation) before sending; two senders at the same time send once.
- **Tick race:** detectors, cursors and transitions in a `BEGIN IMMEDIATE` transaction; at most one live alert
  per fingerprint (partial unique index). The engine never consumes its own events (`alert.*`).
- **Hostile text:** summary and messages are plain text (Telegram without `parse_mode`, e-mail `text/plain`); control characters,
  CR and bidi characters are removed; e-mail subject only from fixed parts (no header injection); lines and message with a
  maximum size. The serial login alert never carries the attempted user (attacker's text; it could be a password).
- **Silencing by type or routine: at most 24 h** (validated on write; a tampered value in the database is ignored).
  Night silence never holds back `critico` (critical).
- A send failure becomes `falhou` (up to `max_tentativas`, waits of 1/5/30 min; if it never left, up to `insistir_h`, without repeating the event) and never brings down the loop; a defective
  detector is isolated (savepoint) and does not bring down the tick.

## Gaps closed on 2026-12-06 (so_avisar, examples, quota, disk, deploys)

- **`rotina.aviso` comes from state, not from a loose event:** active routine + effective `so_avisar` (notify only) rule + last
  decided firing `so_avisar`. A `routine.notice` written by hand into the event log does not open an alert. `severidade` is a closed list
  (`info|aviso|critico`); a tampered value in the database closes the gate (skipped) and does not alert. The routine description goes into
  the summary only after `redact` and `one_line` (no line breaks, no bidi, up to 300). `so_avisar` never creates a job.
- **Operator command `python -m server.routines_cli seed-examples|remove-examples`** runs on the server with the database
  from `COCKPIT_DB`; it is not a route and does not change the route rules (writing routines is still only for hil with a local session;
  the author `seed:exemplos` does not even fit in an `X-Actor`). It uses the same validation path (`create_routine`,
  `upsert_rule`, `update_routine`), writes `created_by = seed:exemplos` and the event `seed.examples`. The examples are born
  disabled, receive the rule and only then are enabled (failure midway = routine disabled, never fires without the rule). A name
  taken by someone else's routine is never touched; `remove-examples` only deletes `created_by = seed:exemplos`.
- **Single yardstick for quota and disk:** the alerts read `thresholds` (the same yardstick as the panel, only the human owner edits);
  there is no second threshold band to keep in sync. A corrupted value in the yardstick falls back to the factory default (never silences an alert
  because of a read error).
- **Deploy recorded only with server data:** project and environment come from the target in the allowlist (`/etc/z-cockpit/
  job-targets.json`, object form), never from the job payload. The deploy payload accepts `commit` (lowercase hex,
  7..40) only when the target declares `"revision": true`; without that the payload remains strict (`{"target"}`) and a tampered
  `commit` is refused (422) by the API and again by the runner. Environment outside `homol|prod`, invalid slug, extra key
  or nonexistent project = not recorded (an event explains). The commit is only accepted
  on the exact line `z-cockpit-deploy-commit: <hex minúsculo 7..40>` of the script output (the last one wins); anything
  else becomes NULL. One row per job (unique index); closing the job again does not record again. Nothing new is
  executed and the deploy approval rules (double confirmation, never retries on its own) did not change.
- **Fixed report actions:** `POST /api/jobs/{id}/actions/{action_id}` is only for the human `hil` with a session (like
  approving). The client sends only the id of the action stored in the execution report; the fixed definition (`publish_front`,
  `install_cockpit`, `restart_cockpit`), the target, the `kind` and the commit (hex) are revalidated by the server against the
  current allowlist and never come from agent text. The action creates a normal `requested` job, which goes through the same
  runner, the approval with double confirmation (for `deploy`/`restart_service`) and the record in `deploys`. An active or completed
  job of the action blocks a duplicate (409); the scripts `deploy/bin/publish-front.sh` and `deploy/bin/deploy.sh`
  publish/install only the approved commit via `git archive` (never the working tree).
- **Main commit:** the git collector reads only the local ref `refs/heads/main` (`rev-parse --verify`, same protections:
  no hooks, no fsmonitor, no lock); output outside the format becomes NULL. The detector does not run git.
- **Tests never touch the production database:** `conftest` swaps the default of `server.db` for a nonexistent path and
  wraps `sqlite3.connect` to refuse any path in `/opt/data/z-cockpit`, at import time (no
  `monkeypatch.undo()` undoes it). A red test repeats the incident (without `COCKPIT_DB`: tick and CLI fail instead of opening
  production).
