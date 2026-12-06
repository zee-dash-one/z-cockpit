---
id: cockpit.api.rede
title: "API: network, targets, traffic and Turbo Watcher"
summary: "Firefox mirror access, network state, probe targets, traffic and the 200 ms Turbo Watcher. Read when changing `/api/network` or `/api/infra/traffic|turbo`."
kind: reference
tags: [api, rede, infrapulse, trafego, turbo]
parent: cockpit.api
status: stable
updated: 2026-12-29
---

# API: network, targets, traffic and Turbo Watcher

> **TL;DR:** Routes: `GET /api/network`, `/api/network/targets` (POST, PATCH, DELETE, check), `GET /api/infra/traffic`, `GET /api/infra/turbo`.

## Context

No handler probes or opens a connection; collection belongs to the timer. Design in [infra-rede.md](../infra-rede.md). Part of the API reference: index in [api.md](../api.md).

## Network and InfraPulse (task 15)

See [infra-rede.md](../infra-rede.md) (design, states and limits). No handler probes, resolves a name, opens a connection or runs a command: what measures is the `rede` collector (60 s), in a separate process. Writing only for the human owner (agent with a token, even with all grants: 403; without a session: 401; read-only mode: 403). Bodies with `extra="forbid"` and strict types (`port: true` or `"443"` give 422).

### `GET /api/network`

```json
{"sampled_at": "2026-12-04T14:00:00Z", "enabled": true, "state": "ok", "level": "green",
 "reason": "2 componente(s) respondendo dentro das faixas", "observed_at": "2026-12-04T13:59:40Z", "age_s": 20,
 "stale": false, "count": 1, "max_targets": 20,
 "collector": {"state": "ok", "age_s": 20, "last_ok_at": "2026-12-04T13:59:40Z", "interval_s": 60},
 "tailscale": {"id": "tailscale", "kind": "tailscale", "label": "Tailscale", "enabled": true, "state": "ok",
   "level": "green", "reason": "Tailscale ativo, 12 de 27 peers online",
   "sample": {"ts": "...", "age_s": 20, "ok": true, "latency_ms": null, "error": null},
   "backend_state": "Running", "self_online": true, "hostname": "my-server", "peers_total": 27, "peers_online": 12},
 "targets": [{"id": 1, "kind": "tcp", "label": "Cloudflare", "host": "one.one.one.one", "port": 443, "enabled": true,
   "state": "ok", "level": "green", "reason": "respondeu",
   "sample": {"ts": "...", "age_s": 20, "ok": true, "latency_ms": 18, "error": null},
   "consecutive_failures": 0, "check_pending": false}]}
```

`state` is the quality of the observation: `ok` (fresh measurement), `unknown` (never measured), `stale` (older than `stale_after_s`, stopped collector or clock went back) and `failed` (collector failed or invalid snapshot). `level` is the health (`green|yellow|red|unknown`) and **is only green with `state=ok`**. **Without any probe enabled the overall level is never green** (Tailscale only: `state=ok`, `level=unknown`, reason "nenhuma sonda cadastrada; ..." (no probe registered); a yellow/red Tailscale still appears). A disabled target comes with `enabled=false`, `reason="desligado"` (disabled) and stays out of the overall level. `observed_at` and `age_s` are those of the **oldest** component. Network disabled in the scale: `state="na"`. From Tailscale only `backend_state`, `self_online`, the node's own `hostname` and the peer counts come out: never IP, key or peer name.

### `POST /api/network/targets` (write, only the human owner, 201)

Body: `{label (1-80), kind: "tcp"|"dns", host, port (inteiro 1-65535; obrigatório em tcp, proibido em dns), enabled=true}` (port: integer 1-65535; required in tcp, forbidden in dns). Validation is syntax only (no `getaddrinfo` in the handler): RFC 1123 name in ASCII or literal IP; rejects `localhost`, `*.localhost`, loopback, link-local (includes 169.254.169.254), unspecified, multicast, reserved, `%` scope, credentials, scheme, path, space/control, numeric/hex last label (`2130706433`, `0x7f000001`) and IP in dns type: **422**. Duplicate (type, host, port): **409**; more than 20 targets: **409**; database locked: **503**.

### `PATCH /api/network/targets/{id}` · `DELETE /api/network/targets/{id}` (write, only the human owner)

PATCH accepts `label`, `host`, `port`, `enabled` (the type does not change; no field: 400). Changing `host` or `port` deletes the target's old measurements. DELETE deletes the target and its measurements. Nonexistent: 404.

### `POST /api/network/targets/{id}/check` (write, 202)

Only writes to `collect_requests` (`collector='rede'`, `net_target_id`); the timer executes and the measurement appears in the `GET`. Deduplicates a request still `requested` (`deduped: true`). Disabled target: 422. The check of a target does not count as a collector run.

### `GET /api/infra/traffic?window=15m|1h|24h|7d` (network traffic)

Public read like the other infra GETs; no writing. `window` outside the list: 422 (default `15m`). Response:

```json
{"interfaces": [{"name": "enp2s0", "label": "Física (enp2s0)", "kind": "physical|tailscale|other",
  "points": [{"ts": "2026-12-04T14:00:05Z", "rx_bps": 1200.0, "tx_bps": 300.0}],
  "current": {"rx_bps": 1200.0, "tx_bps": 300.0, "age_s": 3}, "peak": {"rx_bps": 9000.0, "tx_bps": 800.0},
  "state": "ok|stale|unavailable|unknown",
  "band": {"level": "unknown|green|yellow|red", "reason": "sem faixa", "out_warn_mbps": null, "out_danger_mbps": null}}],
 "window": "15m", "sampled_at": "...", "interval_s": 5, "sampler": true}
```

- `rx_bps`/`tx_bps` are **bytes per second** (contract name). Only aggregate numbers: no IP, peer or destination.
- `15m` and `1h` come from the sampler's in-memory ring (5 s, 720 points per interface); `24h` (1 point per minute) and `7d` (1 point every 10 min) come from `net_traffic` (`trafego` collector). `interval_s` is the expected spacing of the points: the front end breaks the line when the interval between points exceeds 3x that (gap).
- A counter that decreases (restart) or an abnormal interval discards the point; a read failure is a missing point and `state: "unavailable"`, never zero. `unknown`: sampler not running or no reading yet (API just started or not restarted after the deploy); `stale`: last point older than 15 s.
- `band`: the user's optional band (`traffic.out_warn_mbps`/`out_danger_mbps`, in Mbps, absent by default = `sem faixa` (no band), neutral). Only the physical interface is evaluated, it only informs (does not enter Today or the RAG).

`GET/PUT /api/settings/traffic_interfaces`: list of interfaces (`{"interfaces": [...]}`; up to 8 names `[a-z0-9_.-]{1,15}`, excluding `lo`, `docker0`, `br-*`, `veth*`; 422 if invalid). Without a saved value the default applies (physical interface with `/sys/class/net/<if>/device` and `tailscale0`); names that do not exist on the host are ignored. PUT: only the human owner. `traffic_interfaces` key in `ui_settings`. The `trafego` collector accepts `POST /api/sync` with `collector: "trafego"`.

### `GET /api/infra/turbo` (Turbo Watcher, 200 ms on demand)

Public read like the other `GET /api/infra/*`; no writing, no database. `?since=<ts em ms>` (ts em ms = ts in ms; optional, exclusive; `nan`, `inf`, negative and text give 422) returns only the new points (at most 1500). Each call turns on or renews the **15 s lease** of the fast sampler; without calls it sleeps (no reading of /sys or /proc). Several tabs share the same sampler and the same ring (1500 points = 5 min, separate from the 5 s ring). Per-IP limit (token bucket, 20 calls/s, burst of 40): above that, `429` with `Retry-After: 1`.

Compact response in columns (aligned to `ts`):

```json
{"status": "ok|warming|off", "interval_s": 0.2, "lease_s": 15.0, "now": 1796422916170,
 "interfaces": [{"name": "enp2s0", "kind": "physical", "label": "Física (enp2s0)"}],
 "state": {"ifaces": {"enp2s0": "ok|unavailable"}, "cpu": "ok|unavailable", "mem": "ok|unavailable"},
 "cols": {"ts": [1796422917173, 1796422917373], "rx": {"enp2s0": [7244.9, 9769.3]}, "tx": {"enp2s0": [14351.2, 5604.2]},
          "cpu": [9.3, null], "mem": [47.8, 47.8]}}
```

- `ts` in milliseconds (epoch); `rx`/`tx` in bytes per second, rate between two neighboring 200 ms reads.
- `cpu` is the average of a **1 s sliding window** (difference of `/proc/stat` between the current read and the one ~1 s ago), published every 200 ms. The average of a 200 ms window is noisy (the 92 % vs 14 % defect against btop in zlab-dashboard). Window not yet full (< 0.75 s), zero delta or a counter that decreased = `null`. `mem` is read every 200 ms.
- `null` = real gap (read failed, counter restarted): never an invented zero. Two points more than 3 intervals (600 ms) apart are never connected or interpolated.
- `warming`: no fresh point yet (first call); `off`: sampler disabled. API not restarted: 404.
- Measured cost (30 s, 5 calls/s, persistent connection, incremental body of ~440 B): see [infra-rede.md](../infra-rede.md).


## Temporary browser access

**Infra → Rede** and the external browser viewer share `web/app/lib/browser-access.js`. Both require the local Hil session. The Firefox guest gets no access to Cockpit. The browser viewer loads the control on demand and offers login in a separate tab.

- `GET /api/browser-access` reports open, closed or unavailable, remaining seconds, pending action and any last failure. The host runner measures the real state and publishes it to the API. Samples older than 15 seconds are unavailable.
- `POST /api/browser-access` accepts only `{"action":"open"}` or `{"action":"close"}`. Same-origin session validation and the read-only gate apply. A click explicitly approves one fixed script job. The API accepts no network parameters, credentials or commands. Simultaneous or redundant requests return 409. A stale measurement returns 503.
- Only the dedicated host runner consumes the reserved `browser-access` template. It checks ownership, author, immutable action and approval time. An open request older than 30 seconds cannot start. An hour runs from approval. The kernel enforces expiry even while the UI and services are offline. The jobs table retains the outcome.
- The runner and the viewer live in the server repository and are deployed together with the API and the web assets. For rollback, close access first, then restore the previous version.
