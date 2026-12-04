---
id: cockpit.infra-rede
title: "Infra: network, certificates and InfraPulse"
summary: "Index of the cockpit infra: InfraPulse states, network collector, traffic and Turbo, certificates and other signals. Read when touching the Infrastructure sector of Today or Infra and Quotas."
kind: index
tags: [infra, infrapulse, rede, mapa]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Infra: network, certificates and InfraPulse

## Context

Design of what feeds the "Infraestrutura" (Infrastructure) sector of **Hoje** (Today) and the "Infra & Quotas" page. Hil's spec (`z-cockpit-especificacao.md`): InfraPulse shows state and last observation; unknown, stale, failed and not applicable are distinct states; **never green for old or absent data**.

The details are in the children below; the route contract is in [api.md](api.md).

## Map

| Node | What it has | When to read |
| --- | --- | --- |
| [estado.md](infra-rede/estado.md) | `state` and `level` axes, single rule of `pulse_item` | when interpreting or changing the state of an item |
| [rede.md](infra-rede/rede.md) | `rede` collector, probes, `network` scale, network in RAG | when touching Tailscale, probes or network alerts |
| [trafego.md](infra-rede/trafego.md) | traffic, CPU and memory at 5 s, `trafego` collector, Turbo at 200 ms | when touching live charts or samplers |
| [certificados.md](infra-rede/certificados.md) | `tls` collector, `linkreg`, backup, databases and quotas, limits | when registering links or touching these signals |
