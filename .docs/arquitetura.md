---
id: cockpit.arquitetura
title: "Cockpit architecture"
summary: "Design, systemd units, stack, components, read and approval-gated write flows, collectors, portal and degradation. Read before touching services, collectors or the job flow."
kind: reference
tags: [arquitetura, coletores, systemd, jobs]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Architecture

## Context

Cockpit architecture: one HTTP process (FastAPI), one SQLite database, three systemd units and pull collectors. Status: live. Read when touching services, collectors, the job approval flow or degradation. Tables in [modelo-dados.md](modelo-dados.md); access rules in [seguranca.md](seguranca.md).

## How to read just one part

```sh
python3 zk show cockpit.arquitetura --toc
python3 zk show cockpit.arquitetura#collectors
```

## Design

```
browser (LAN / Tailscale)
  │ https://${COCKPIT_HOST}.../cockpit/
  ▼
nginx :443  (current TLS block of /opt/zlab/nginx/nginx.conf)
  ├─ /cockpit/                 → 301 to /cockpit/app/ (no shell at the root anymore)
  ├─ /cockpit/app/             → static: front end from web/app (/opt/data/z-cockpit/www/app/)
  ├─ /cockpit/snapshot.json    → static: last snapshot written by the timer
  └─ /cockpit/api/             → 127.0.0.1:9090/api/  (FastAPI)
                              │
                              ├─ SQLite  /opt/data/z-cockpit/cockpit.db  (WAL)
                              ├─ collectors  z-cockpit-collect.timer (1–10 min; runs collect_requests; writes snapshot.json)
                              ├─ runner      z-cockpit-runner (approved jobs)
                              └─ broker      /run/z-vault/broker.sock          (phase 2)
                                                 └─ z-vault  /opt/data/z-vault/vault.db
```

The `/cockpit/` and `/cockpit/api/` blocks only accept `GET POST PUT PATCH DELETE` (the UI uses `PUT` and `DELETE` for
permissions, network targets and databases) and a 16 KB body; the knowledge editor (`/cockpit/api/knowledge`) goes up to 64 KB.
The `/cockpit/` root has responded 301 to `/cockpit/app/` since 2026-12-12; the old `www/index.html` is kept as a backup.

One HTTP process, one database, three systemd units, all with the system user `zcockpit` (without `DynamicUser`):

| Unit | Network | Role |
| --- | --- | --- |
| `z-cockpit.service` | only `127.0.0.1` (`IPAddressAllow=localhost`) | HTTP API |
| `z-cockpit-collect.service` + `.timer` | outbound allowed (http/tls) | collectors, collection requests, `snapshot.json` |
| `z-cockpit-runner.service` | according to the `kind` | approved jobs |

The runner and the collectors are separated from the server on purpose: **an HTTP request never runs a command**.

## Stack

| Layer | Choice | Reason |
| --- | --- | --- |
| Backend | Python 3 + FastAPI + Uvicorn | clear payload validation and routes; it is already the language of `zlab-dashboard` |
| Database | SQLite (WAL) | same standard as `notifications.db`; backup by copy |
| Frontend | Vite + Svelte, static build | small bundle, no runtime; inherits the portal's color tokens |
| Static | served by nginx (front end from `web/app` published to `/opt/data/z-cockpit/www/` by the `deploy` job with `deploy/publish-front.sh <commit>`; the manual `deploy/publish-web.sh` remains available, along with `snapshot.json`) | the screen opens even with the API down; the directory is already mounted in the nginx container |
| Unit | systemd, user `zcockpit`; HTTP only on `127.0.0.1` | hardening following `zlab-dashboard.service`, without `DynamicUser` |

**Why no Supabase/Convex in the cockpit:** they are product stack (`devotio` uses Convex, `neon-maze` uses Supabase). In the cockpit, an external cloud becomes a dependency and a cost for the one screen that needs to work when everything else is broken. The ecosystem is already local-first.

**Why no Next.js:** it would be a second frontend, with another look and another build, for a single-user screen. The static SPA keeps "one box, one deploy".

## Components

| Component | Responsibility |
| --- | --- |
| `server/app.py` | HTTP routes and validation (the static files belong to nginx) |
| `server/snapshot.py` | writes `snapshot.json` (same content as `/api/today`, with `sampled_at`) atomically at the end of each timer cycle, in `COCKPIT_WWW` (default `/opt/data/z-cockpit/www`); a failure there does not take down the collectors |
| `server/db.py` | WAL connection, migrations, `busy_timeout` |
| `server/collectors/*` | each observation source, idempotent by `slug` |
| `server/runner.py` | consumes approved `jobs`, executes with timeout, records the result |
| `web/` | SPA: 5 routes + portfolio table + inline editing |
| `cli/proj` | quick writes in the terminal (`next`, `active`, `stage`, `note`, `db add`, `db scan`) |
| `db/schema.sql` | DDL |

External component (phase 2): `zvault` (its own package, its own database and keys), consumed by the broker and by the CLI. The cockpit stores only metadata. See [cofre.md](cofre.md).

## Read flow

1. A collector writes append-only rows (`checks`, `deploys`, `agent_runs`…).
2. `GET /api/today` and `GET /api/projects` compute the current state (last row per key) and the RAG.
3. Response with `sampled_at` per block. If a block is old, `stale: true` and the age come with it.
4. The SPA renders; if the API fails, it reads `/cockpit/snapshot.json` (served by nginx) and shows the badge with the snapshot's age.

## Write and approval flow (two phases)

```
producer (agent/script)           UI (you)                  runner
      │                              │                        │
      ├─ POST /api/jobs ────────────►│                        │
      │  state=requested             │                        │
      │  fixed payload               │                        │
      │                              ├─ (or) POST /api/jobs/from-template
      │                              │  only the template id  │
      │                              ├─ POST /api/jobs/:id/approve
      │                              │  state=approved        │
      │                              │                        ├─ picks approved
      │                              │                        ├─ runs (timeout, allowlist)
      │                              │                        └─ done/failed + event
```

Rules:

- The UI approves jobs and only creates a job from a **fixed template defined on the server** (it sends the template id, never content). It never composes a command. Every job goes through approval, and only `melchior` approves.
- `POST /api/jobs` requires a producer token (`/opt/data/z-cockpit/producer.token`).
- `kind` is closed: `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (doc management, its own runner: [conhecimento/gestao.md](conhecimento/gestao.md)).
- An unapproved job expires in 24h.
- Every run records `exit_code`, `log_path` and an `event`.

## Collectors

| Collector | Every | Source |
| --- | --- | --- |
| git | 5 min | `git log`, `status --porcelain`, ahead/behind |
| http | 2 min | HEAD/GET on the production URLs, 3-strike |
| tls | 1 h | `openssl s_client` |
| docker | 5 min | `docker ps` + project→container map |
| todo | 10 min | `.todo/*.md` (checkbox) |
| adr | 1 h | `docs/adr/*.md` and `.docs/` |
| quotas | 1 h | `agent-control.sh status`, `rate-limiter.sh status` |
| backups | 1 h | mtime of `${COCKPIT_BACKUP_DIR}` |
| sqlite | 15 min (stats); `quick_check` weekly <200MB, monthly >200MB, skips >2GB | `databases` registry, `mode=ro` opening |
| vault (phase 2) | 15 min | `zvault` metadata, never values |
| notifications | 1 min | read of `notifications.db` (copy) |

All are **pull**. Push exists only for deploy and agent, via `POST /api/jobs`, `POST /api/ingest/*` and `POST /api/projects/:slug/events`.

**On-demand collection:** `POST /api/sync` and `POST /api/databases/{id}/check` only write a row to `collect_requests`. The collector timer picks up pending requests on the next cycle, runs them and records the result in the same row.

**Without a collector ("não monitorado", not monitored):** free tiers, DNS, web terminal and `.env` drift. 9router has a collector for OpenRouter per account (the exporter is not installed yet): see [motor-alertas.md](agendamento/motor-alertas.md).

The database collector only reads: it opens each `databases.path` with `mode=ro` and `query_only`, measures size/pages/WAL and runs `quick_check` in the defined window. It never writes, never runs `VACUUM`, never opens `mode=rw`. Full rules in [bancos.md](bancos.md).

## Integration with the portal

The homelab's `index.html` has the cards hardcoded in an `apps` array. The path is:

1. **Done (2026-12-12):** "Cockpit" card pointing to `/cockpit/app/` (the `/cockpit/` root redirects).
2. **Later:** the portal starts generating the cards from `GET /api/projects?view=cards`, removing the duplication.

It is not a prerequisite of the MVP.

## Degradation

| Failure | Behavior |
| --- | --- |
| collector stopped | block marked `stale`, with age; never hides |
| API down | nginx keeps serving the shell and `snapshot.json`; the screen shows the snapshot with an age badge |
| timer stopped | `snapshot.json` ages and the age badge shows it; never appears as current |
| database | WAL + `busy_timeout`; daily backup in `${COCKPIT_BACKUP_DIR}` |
| orphan job | expires in 24h |
| collection request without a runner | stays `requested`; the screen shows the request's age |
| two writers | WAL solves it; short write with retry |

## Out of scope

- GitHub webhook (local polling is enough; the repositories are local)
- Grafana or Prometheus
- cost in reais
- exposure through Funnel
- secret rotation through the cockpit (only in the `zvault` CLI)

## Failure modes

| Failure | Expected behavior |
| --- | --- |
| collector stopped | `stale` block with age; the screen does not lie |
| API down | nginx serves the shell and `snapshot.json` (written by the timer) with an age badge |
| corrupted database | restore from the daily backup; WAL narrows the window |
| orphan job | expires in 24h |
| concurrent write | WAL + short retry; `409` on conflict |
| stuck runner | a job in `running` for >2× the timeout is marked `failed` |
