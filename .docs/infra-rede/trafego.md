---
id: cockpit.infra-rede.trafego
title: "Infra: traffic, CPU and Turbo"
summary: "Traffic, CPU and memory sampler (5 s), `trafego` collector and the on-demand 200 ms Turbo sampler, with measured costs. Read when touching live charts or these samplers."
kind: reference
tags: [infra, trafego, turbo, amostrador, cpu]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-28
---

# Infra: traffic and Turbo

## Context

**TL;DR:** only aggregated counters from `/sys` and `/proc` (no IP). [Traffic](#traffic-inbound-and-outbound) is sampled at 5 s in the API process; [Turbo](#turbo-on-demand-200-ms-sampler) at 200 ms while there is a 15 s lease. Contract in [api.md](../api.md).

## Traffic (inbound and outbound)

Only aggregated byte counters from `/sys/class/net/<if>/statistics/{rx,tx}_bytes` (reading a /sys file is not executing a command). No IP, peer name or destination. Interfaces: default = the physical one (with `device`) and `tailscale0`; ignores `lo`, `docker0`, `br-*`, `veth*`; list in `ui_settings` (`traffic_interfaces`), names validated by `^[a-z0-9_.-]{1,15}$` and only those that exist.

- **Sampler (5 s, in the API process).** Thread started in lifespan and stopped on shutdown (`server/traffic.py`); ring of 720 points per interface (1 h). Cost: 4 reads of a tiny file per tick with 2 interfaces and about 60 KB of memory; nothing on disk. `COCKPIT_TRAFFIC_SAMPLER=0` turns it off. A single API process (with several workers each would have its own ring). Restarting the API resets the ring (the 15 min/1 h chart starts over); the long history is not lost.
- **CPU and memory (same sampler).** On each tick the sampler also reads `/proc/stat` and `/proc/meminfo` (2 more file reads) and keeps the last CPU point (ring of 720 points) and memory point; see `GET /api/infra/live` in api.md. Reason: the `cpu_percent` of the `infra` collector (zlab-dashboard) uses a 0.2 s window that catches the cockpit's own Python collector (92% against 14% in btop). The old `infra` collector keeps writing the short window into `infra_samples` until we decide to replace it. The old `infra_samples` history was zeroed by Hil on 2026-12-04 (backup at `/opt/data/z-cockpit/backups/cockpit-antes-reset-cpu.db`).
- **Rate** = difference / dt. A counter that decreases discards the point (no false peak); dt <= 0 or > 3x the interval becomes a gap; a read failure is an absent point and state `unavailable`, never zero.
- **`trafego` collector (60 s, timer).** Writes `net_traffic` (`iface`, `ts`, `rx_bytes`, `tx_bytes`); 30-day retention. The route computes the rates between neighboring rows (same rules) and aggregates: 24 h per minute, 7 d in 10 min buckets.
- **User's band (optional).** `traffic.out_warn_mbps` / `out_danger_mbps` in megabits per second; absent by default (no band, neutral). Applies only to the outbound of the physical interface, appears on the **Rede** (Network) tab and does not feed a Today alert.
- Depends on restarting the API: the route and the sampler (without a restart the route gives 404 and the front shows "Tráfego ainda não disponível no servidor", traffic not yet available on the server). The table is born in the startup migration, and the `trafego` collector enters the next timer cycle after the code deploy.

## Turbo (on-demand 200 ms sampler)

`server/turbo.py`: own thread, **sleeping on an `Event` without a lease** (zero cost). `GET /api/infra/turbo` renews a 15 s lease; while it holds, the thread reads `/sys/class/net/<if>/statistics`, `/proc/stat` and `/proc/meminfo` every 200 ms and keeps 1500 points (5 min) in memory. It reuses the validations from `traffic.py` (name regex, `rate`, `cpu_rate`, discarding of counter reset, abnormal dt, zero CPU delta). On waking, the baseline is rebuilt.

- **Traffic**: rate between two neighboring 200 ms reads (quantized by packets, but real). **CPU**: 1 s sliding window (current read against the one from ~1 s ago; window < 0.75 s, zero delta and a counter that decreased become a gap), published every 200 ms: avoids the noise of 200 ms windows. **Memory**: read on each tick.
- **Abuse**: there is only one sampler (shared lease, no client forces more than one). Token bucket per IP (`X-Real-IP` or the socket address): 20/s, burst of 40, maximum of 256 keys; `429` above that. A hostile `since` gives 422 or an empty reply.
- **Transport**: polling at 5 calls/s, incremental columnar body (~440 B). Measured with the temporary API (127.0.0.1:9191, persistent connection, 30 s): latency p50 5.7 ms, p95 7.1 ms, max 7.6 ms; API process CPU 3.4 % of one core (200 ms sampler + 5 calls/s). Via nginx (HTTPS) an equivalent route costs ~1.6 ms more (p50 7.2 ms against 5.6 ms direct). Without a lease (expired lease) the process stayed at ~0.2 % of one core (only the normal 5 s sampler). In the browser (headless Chromium, 4 canvases, 2x), frame cost in JavaScript: 30 s scale mean 0.66 ms, p95 1.0 ms, max 2.8 ms; 5 min scale with the ring full (1500 points) mean 1.82 ms, p95 2.6 ms, max 9.2 ms (16 ms budget). Never more than 1 request in flight. Negligible overhead: **polling stays**, without SSE or long-poll.

Only updating the API with a restart makes the route and sampler exist. Contract in [api.md](../api.md).
