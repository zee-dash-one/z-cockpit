---
id: cockpit.infra-rede.rede
title: "Infra: network collector, scale and RAG"
summary: "`rede` collector (Tailscale and tcp/dns probes), the user's `network` scale and where the network enters RAG. Read when touching the network collector, the probes or server alert decisions."
kind: reference
tags: [infra, rede, tailscale, sondas, coletor]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-28
---

# Infra: network

## Context

**TL;DR:** the `rede` collector (60 s) reads the Tailscale snapshot and runs only the probes the owner registered; the scale is the user's; the network is a server signal and does not enter the projects' Operation. See [collector](#rede-collector-60-s-servercollectorsredepy), [scale](#users-scale-network-in-cockpitconfig-or-put-apisettingsthresholds) and [RAG](#where-the-network-enters-rag). States in [estado.md](estado.md).

## Network

### `rede` collector (60 s, `server/collectors/rede.py`)

- **Tailscale.** `deploy/bin/host-snapshot.sh` (root, 1 min timer) runs `tailscale status --json` as melchior and passes it through a `jq` filter **in the pipe**: the raw JSON (IPs, node keys, peer names) never touches the disk. It outputs `tailscale.json` with only `backend_state`, `self_online`, the node's own `hostname`, `peers_total` and `peers_online`. The collector reads with `read_snapshot` (refuses symlink, large file and a snapshot older than 5 min) and **validates again** each field (enum, regex, real integers, online <= total); what does not pass becomes an `ok=0` row ("retrato inválido", invalid snapshot, `state=failed`). An absent or old snapshot generates no row: the data ages and becomes `stale`.
- **Outbound probes**, only those the owner registered (`net_targets`; nothing fixed in the code):
  - `tcp`: resolves the name once, refuses if **any** address is loopback/link-local/reserved (DNS rebinding), connects to the already validated IP (no new resolution), measures only the connect time and closes. Sends nothing. 3 s timeout.
  - `dns`: resolves the name and measures the time (3 s). A reply that is not a list of 1 to 64 valid IPs is an error ("DNS que devolve lixo", DNS that returns garbage).
  - Each probe runs in a daemon thread with a cap (8 s per target, 30 s in total; the runner cuts the collector at 60 s); `getaddrinfo` has no timeout of its own, which is why resolution is also limited by thread. The probes run in parallel.
  - The stored error is a **fixed category** (`conexão recusada`, `tempo esgotado`, `sem rota`, `nome não resolve`...), never the exception text: no resolved IP goes to the database, the API or the log.
- Each measurement becomes a row of `net_samples` (retention: 30 days; then one per day per target for up to 1 year). Two measurements of the same target in the same second (check and cycle) become one.
- An `unavailable` collector (no targets and no snapshot) is recorded as a failure: it appears `failed` in `/api/collect/status`.

### User's scale (`network`, in `/cockpit/config/` or `PUT /api/settings/thresholds`)

| Field | Default | Effect |
| --- | --- | --- |
| `latency_warn_ms` | 300 | latency of the last good measurement: yellow from here on |
| `latency_danger_ms` | 2500 | red above (maximum 3000: the probe gives up at 3 s) |
| `warn_failures` | 1 | consecutive failures of a probe: yellow |
| `danger_failures` | 3 | consecutive failures: red |
| `stale_after_s` | 300 | a measurement older than this is `stale` (minimum 120) |

Warning must be lower than danger (422). No "peers online in %": an offline peer is normal (phone, laptop), so there is no band for it; the counts appear only as information. **With no probe turned on, the overall network level is never green** (spec: network absent or without targets is `unknown`/`na`): with only healthy Tailscale the `rede` item comes `state=ok`, `level=unknown`, reason "nenhuma sonda cadastrada; ..." (no probe registered; this is what appears right after the deploy, until Hil registers targets); yellow or red Tailscale keeps appearing. Tailscale: `Running` with the node online is green; `Starting` yellow; any other state or an offline node, red.

### Where the network enters RAG

Decision (Hil may revise): the network is a signal of the **server** (`infra.network`), without a project, like quota; but, unlike quota, it does **not** enter the Operation of each project, because a probe the owner pointed at any destination would bring down all active projects for a reason that is not theirs. The criterion is that of `db.health`: the signal applies to what it measures. It goes to Today (`network_alerts` and a line in `warnings`) and to `server_health` (`degraded`; served in `/api/agent/context`, with the signal exposed as `signals["infra.network"]`), and only when it is red **with fresh data**; `unknown`/`stale`/`na` never alert nor paint green. To connect it to the projects' Operation later: add `derive.network_signal` in `derive_project` (same point where `ctx["quota"]` comes in).
