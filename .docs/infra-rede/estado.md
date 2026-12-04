---
id: cockpit.infra-rede.estado
title: "Infra: state and level (two axes)"
summary: "The `state` and `level` axes of InfraPulse, when each value applies and the single rule of `pulse_item`. Read when interpreting a yellow, red or unknown item, or when touching signals."
kind: reference
tags: [infra, infrapulse, estado, nivel]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-28
---

# State and level (two axes)

## Context

**TL;DR:** `state` measures the quality of the observation; `level` measures health by the user's scale; `level` is never green when `state != ok`. Part of the [infra index](../infra-rede.md); collectors in [network](rede.md) and [certificates](certificados.md).

## State and level (two axes)

| Axis | Values | Says |
| --- | --- | --- |
| `state` | `ok` · `unknown` · `stale` · `failed` · `na` | the quality of the **observation** |
| `level` | `green` · `yellow` · `red` · `unknown` | the **health**, by the user's scale |

| `state` | When |
| --- | --- |
| `ok` | fresh observation (collector ok and measurement within `stale_after_s`) |
| `unknown` | never observed (collector never ran, target never measured, no row) |
| `stale` | old data: collector stopped (3x the interval), measurement older than `stale_after_s`, or the clock went back (measurement "in the future", beyond 120 s; collector run in the future, beyond 1 h) |
| `failed` | the collector's last cycle failed, or the Tailscale snapshot came in invalid |
| `na` | not applicable: no registered target (certificates, databases) or signal turned off in the scale |

Single rule, in the `pulse_item` constructor (`server/api_infra.py`): `level` is never `green` when `state != ok`, and `na` is always `unknown`. A down probe with fresh data is `state=ok` and `level=red` (the observation is good, the health is not). Old data with red underneath is not "improved" to green: it simply never turns green.
