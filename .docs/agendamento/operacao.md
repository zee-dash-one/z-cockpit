---
id: cockpit.agendamento.operacao
title: "Routines: execution, failures and resources"
summary: "Agent contract, failures and retries, retention, screens, resource limits, git routine, and security. Read when operating or extending."
kind: reference
tags: [agendamento, rotinas, falhas, seguranca]
parent: cockpit.agendamento
status: stable
updated: 2026-12-29
---

# Routines: execution, failures and resources

## Context

How a routine behaves in production: what the agent reports, when it retries, how much it keeps, which screens exist, how not to exhaust the server or the quotas and who may write. The behavior in force is in [nucleo.md](nucleo.md) and [motor-alertas.md](motor-alertas.md).

## Agent contract

Every agent runs through the wrapper (`agent_wrapper`) and follows the same contract:

1. reports **start** and **end** with a structured result (state, short summary, artifact);
2. sends a **heartbeat** in long executions;
3. if it starts and does not report within the routine's deadline, the server writes `run.timeout` and opens an alert;
4. never decides its own approval: it comes from the agent's current permission or from Hil.

## Failures and retries

The failure is classified first, because each type calls for a reaction:

| Type | Example | Reaction |
|------|---------|--------|
| **Transient** | timeout, network, a script that exits with 75 | retry with growing wait: 1 min, 5 min, 30 min |
| **Exhausted quota** | the agent hit the limit | does not insist: waits for the reset or moves to the next agent in the existing fallback chain |
| **Permanent** | logic error, permission denied, repeated exit ≠ 0 | no retry; opens an alert |

Fixed rules:

- at most **3 retries** per firing;
- only an action marked as **idempotent** retries on its own; deploy and service restart **never** retry on their own;
- a **script** gets more time on each attempt: 100%, 150%, 200% of the limit, capped at 60 min (see below);
- each attempt counts toward the daily limit and writes `run.retry_scheduled`;
- N consecutive failures **pause** the routine and open an alert; only Hil resumes (rule `pausa_por_falha`);
- retries and waits have a global default and Hil changes them per routine.

### Script time limit

`COCKPIT_JOB_TIMEOUT_SCRIPT` in the service environment sets the limit of the first attempt (seconds; the code default is 600). `script_timeout(attempt)` in `server/config.py` adds half of it per retry. The cap, `SCRIPT_TIMEOUT_MAX` (3600 s), stays below the `TimeoutStartSec=3900` of `z-cockpit-script-runner.service`, so the runner ends the script and records the reason before systemd does. The runner starts for each job, so a new value needs no restart.

A script that may retry must be safe to run again and must **resume**, not only repeat:

- exit **75** when the work is incomplete and a new run can finish it; any other non-zero exit stays permanent;
- keep on disk what is already done, so the retry does the missing part instead of finding "nothing new" and ending as a success;
- save cursors and feed state only after the data they cover is stored.

Scripts run one at a time in this unit: a long retry delays the next scheduled script, it does not cancel it.

## Retention

- `pipeline_events`: **90 days**.
- Alerts: stay until Hil **dismisses** them; dismissed ones disappear from the bell at once and are deleted after 90 days.

## Screens (new CRUD)

| Screen | Does |
|------|-----|
| **Rotinas** (Routines; cron management) | create, edit, pause, resume and delete routines; see the next firing, history of firings and retries; edit the execution rules of each one |
| **Notificações** (Notifications) | alerts (acknowledge, dismiss), channels (register, test, disable) and notice rules |

The component pattern of the two screens will be defined by Hil later; they are born with the current components.

## Resources and performance

The system must be light and must not exhaust the server or the agents' quotas. Hil's request: everything as **fixed and scripted** as possible.

- **Timeout default:** **30 minutes without heartbeat** (not total duration). A long task that keeps reporting never times out. Global value, adjustable per routine.
- **Light `tick`:** only reads and writes SQLite; does no heavy I/O, calls no network or agent. Target: finish well under 1 second; if it takes more than 5 s, it writes a warning event.
- **Global concurrency:** at most `max_agent_jobs` agent jobs and `max_script_jobs` scripts at the same time (Hil's values, default 5 and 2), never two of the same agent. The rest waits in the queue; nothing is discarded.
- **`recursos` rule** (execution rule): the gate skips the firing if server load, free memory or disk exceed Hil's limit, and records the reason.
- **Containment in systemd:** the `tick` and the runner run with low `CPUQuota`, `MemoryMax` and `Nice`; a runaway job does not bring down the server.
- **Agents:** every execution respects the quota (the band of the user's yardstick and the daily limit), uses the fallback chain and never runs in parallel with another of the same agent.
- **Git:** the collector reads only **local** references (cheap, no network). There is no automatic `fetch` in this version.
- **Staggering:** firings with the same time (e.g. several routines at 07:00) are spread over a few seconds, to avoid a peak.

## Git routine (event `git.main_changed`)

When the collector notices that the last commit of a project's `main` changed, it writes `git.main_changed`. The fixed routine (script, no agent) then updates what the cockpit knows about the project (last commit, recent commit signal, summary) and, if main has moved past what is in prod, records that in the daily summary. Bringing changes from the remote to the local copy is **not** part of this version.

## Promote-or-verify pattern (routine scripts)

Scripts that push something to production from the server's local Git (routine `script_zcron`, e.g. a routine that promotes a portal) use the shell library `deploy/lib/promote-or-verify.sh` (installed in `/opt/z-cockpit/lib/` with the rest of the deploy).

**Contract**

1. **Desired** = Git tree at `origin/main:<caminho>` (path) of the artifact to publish.
2. **Recorded** = hash written after the last successful deploy (project state file, e.g. `ultima-arvore`).
3. **Production** = HTTP or equivalent checks defined by the project (`conferir_producao`).

**Behavior**

- Desired = recorded → **exit 0** (nothing to do).
- Local Git with an empty/corrupted object, but desired = recorded → repairs 0-byte objects, reads `origin` if needed, **checks production** → **exit 0** (does not count a failure in the routine).
- Desired ≠ recorded and preconditions ok → runs the promotion pipeline → writes the recorded value → **exit 0**.
- **Exit 1** only when there is a **real pending item** (there is something new in `origin` to push) and the script **cannot** promote safely (irreparable git, local `main` behind `origin`, stray files in the path, tests/deploy failed, production does not check out).

Runner `deploy` jobs (explicit commit, marker `z-cockpit-deploy-commit:`) are another path; the comparison with prod is in the `deploys` table. Both share the idea: **push or prove it is already there**; do not raise alarms for a broken local Git if production is already on target.

## Security

- Writing routines, rules, channels and permissions: only `hil` with a local session (same rule as the vault and the per-agent permission).
- An agent reads its own routines and events; it does not create or change routines.
- `pipeline_events` is append-only; `detail_json` goes through the same secret redaction as the logs.
- The `tick` runs as `zcockpit`, without network and without access to the vault.
- Each new action type requires a red test (escalation, repetition, race between two `tick`, bypassed rule).
