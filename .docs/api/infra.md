---
id: cockpit.api.infra
title: "API: infra, live CPU, summary and incidents"
summary: "Infra status, live CPU and memory, InfraPulse summary and events/incidents. Read when consuming `/api/infra*` or `/api/events`."
kind: reference
tags: [api, infra, infrapulse, eventos, incidentes]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: infra, live CPU, summary and incidents

> **TL;DR:** Routes: `GET /api/infra`, `GET /api/infra/live`, `GET /api/infra/summary`, `POST /api/events`, `POST /api/events/{id}/resolve`, `GET /api/events`.

## Context

Public infra reads and the record of incidents, decisions and notes (`/api/events`). Part of the API reference: index in [api.md](../api.md).

## Network and InfraPulse: live and summary

### `GET /api/infra/live` (live CPU and memory)

Public read; no writing. The same 5 s traffic sampler reads `/proc/stat` and `/proc/meminfo` (files only, no command) and the route returns the last point:

```json
{"cpu": {"percent": 14.2, "age_s": 3, "window_s": 5.0}, "cpu_state": "ok|stale|unavailable|unknown",
 "mem": {"percent": 41.0, "age_s": 3, "total_bytes": 16700000000, "available_bytes": 9800000000}, "mem_state": "ok|...",
 "sampled_at": "...", "interval_s": 5, "sampler": true}
```

- `cpu.percent` is the real average of the window between two consecutive reads of `/proc/stat` (100 * (1 - Δocioso/Δtotal), ocioso (idle) = idle + iowait), like btop. Discards the point if Δ total <= 0, the counter decreased, dt <= 0 or dt > 15 s. `window_s` is the real dt.
- `mem.percent` = 100 * (1 - MemAvailable / MemTotal).
- Read failure: `*_state: "unavailable"` and the field `null`; no fresh point (more than 15 s): `stale` and `null`; sampler off or just started (or API not restarted: the route does not even exist, 404): `unknown`/`null`. Never an invented zero.
- The front end uses these values in the CPU and Memory card of the dashboard and in the Host tab ("média de 5 s", 5 s average); without the route or on failure, it falls back to the `cpu_percent`/`mem_percent` of the `infra` collector, marked "média 1 min do coletor / janela curta" (collector 1 min average / short window).

### `GET /api/infra/summary` (InfraPulse)

```json
{"sampled_at": "2026-12-04T14:00:00Z", "items": [
 {"id": "rede", "label": "Rede", "state": "ok", "level": "green", "reason": "2 componente(s) respondendo dentro das faixas",
  "observed_at": "2026-12-04T13:59:40Z", "age_s": 20, "detail_href": "#/infra"},
 {"id": "backup", "label": "Backup", "state": "stale", "level": "unknown", "reason": "coletor backups parado há 4 h", "observed_at": "...", "age_s": 14400, "detail_href": "#/infra"},
 {"id": "bancos", "label": "Bancos", "state": "na", "level": "unknown", "reason": "nenhum banco SQLite registrado", "observed_at": null, "age_s": null, "detail_href": "#/bancos"},
 {"id": "certificados", "label": "Certificados", "state": "na", "level": "unknown", "reason": "nenhum certificado monitorado", "observed_at": null, "age_s": null, "detail_href": "#/infra"},
 {"id": "quotas", "label": "Quotas", "state": "ok", "level": "yellow", "reason": "codex:tokens (monthly) em 75% do limite (aviso a partir de 70%)", "observed_at": "...", "age_s": 300, "detail_href": "#/infra"}]}
```

Always six items, in this order (the sixth, `cofre`, came with phase 3 of zvault: `na` without configuration, warning with the vault locked, `failed` with broker or token unavailable; `detail_href` `#/infra/cofre`). `state`: `ok` (fresh observation), `unknown` (never observed), `stale` (old data: stopped collector, old measurement or clock went back), `failed` (collector failed) and `na` (not applicable: no registered target or signal disabled in the scale). `level` follows the RAG and **is never `green` with a `state` different from `ok`**; `na` is always `unknown`. `observed_at`/`age_s`: last ok observation of the collector (in the network, the oldest component). Sources: `rede` (above), `backup` (worst service, `backup` scale), `bancos` (worst SQLite database, `database` scale; without a registered database: `na`), `certificados` (https hosts of `prod` links of non-archived projects; **zero targets = `na`**; otherwise the shortest deadline, `cert` scale) and `quotas` (the worst daily/weekly/monthly window among providers, `quota` scale; `1m` and `30m` are rate limits and are left out, as in the RAG).

### Other changes

`GET /api/infra` gains the `network` block (`state`, `level`, `reason`, `observed_at`, `age_s`, `stale`, `targets`, `targets_enabled`, `failing`, `tailscale`). `GET /api/today` gains `network_alerts` and one line in `warnings` ("Rede em vermelho: ...", network in red) per component in red with fresh data. `server_health` (served in `/api/agent/context`) gains `network` and `signals["infra.network"]` and becomes `degraded` with the network in red. `POST /api/sync` accepts `collector: "rede"`. The network does **not** enter the per-project RAG (see infra-rede.md).

## Infra and incidents (task 04)


### `GET /api/infra`

Read-only. Blocks: `host` (last sample from `zlab-dashboard`: `state` ok|stale|indisponível|sem dado (unavailable, no data), `cpu_percent`, `mem_percent`, `disks`, `uptime_s`, `ts`, `age_s`, `stale`; stale = age above 3x the 1 min interval or collector not `ok`), `services` (`items`, `down`), `backups` (per service: `level`, `value.age_days`, `reason`), `certs` (per host: `days_left` recalculated from `not_after` with the current time, `level`), `quotas` (last value per provider and window: `used`, `limit`, `pct`, `level`), `docker` (last state of the collector: `total`, `running`, `down`), `deploys` (10 most recent: `project`, `ts`, `ref`, `source`, `ok`, `note`, `env` homol|prod (staging|prod), `commit_sha`, `job_id`) and `cofre`. `free_tiers`, `dns` and `terminal_web` come as `{"state":"não monitorado"}`; `cofre` as `{"state":"não monitorado","note":"zvault ainda não existe (projeto /data/git/z-one/z-vault)"}` (não monitorado = not monitored; the note says zvault does not exist yet).

Threshold bands: **configurable** (`/api/settings/thresholds`), the same scale as the project RAG. Factory defaults: backup <3 days green, 3 to 7 yellow, >7 red (mtime more than 1 h in the future: yellow); cert >14 green, 7 to 14 yellow, <7 red (expired = negative days = red); quota <70% green, 70 to 90% yellow, >90% red (before, the Infra screen used 80/90; now it follows [visoes.md](../visoes.md)). A disabled signal comes as `unknown` with reason "desligado" (disabled). Data from a `stale`, `failed` or never-run collector becomes `unknown`, never green.

The `infra` collector reads `COCKPIT_ZLAB_SNAPSHOT_URL` (default `http://127.0.0.1:9087/snapshot`), which may only point to loopback (otherwise `unavailable`, without a request), with no redirect or proxy, response up to 256 KB. An invalid field (swapped type, NaN, Infinity, percentage outside 0..100) becomes NULL; `schema` different from 1 produces a warning. Samples in `infra_samples`, 30-day retention.


### `POST /api/events` (write) · `POST /api/events/{id}/resolve` (write) · `GET /api/events?open=1&kind=&project=&limit=`

POST body: `{ "kind": "incident|decision|note|alert", "severity": "info|warning|critical" (padrão info), "body": "1 a 4000 caracteres", "project": "slug opcional" }` (default info; body of 1 to 4000 characters; optional slug); an extra field, a value outside the list or a larger body: 422; nonexistent project: 404; Requires `editar` on `servidor`. The body goes through `redact`. `resolve` sets `resolved_at`: nonexistent id 404, already resolved **409**. An open incident counts in `load` until resolved.
