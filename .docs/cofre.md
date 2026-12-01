---
id: cockpit.cofre
title: Project secrets vault
summary: "Index of the project secrets vault (dev, homol, prod) in the cockpit: the live zvault integration and the original design. Read when touching secrets, reveal or the vault collector."
kind: index
tags: [cofre, segredos, zvault, mapa]
parent: cockpit
status: stable
updated: 2026-12-28
---

# Project secrets vault

## Context

Vault for **project** credentials (`dev`, `homol` and `prod`), separate from the CUBU login vault. The source of the vault design is the `zvault` repository: <https://github.com/zee-dash-one/z-vault> (local: `/data/git/z-one/z-vault/.docs/cofre.md`); what lives here is the integration with the cockpit. **Live since 2026-12-05** (broker installed, token delivered, collector green). The cockpit stores only metadata; the value never enters the database, nor the browser in `prod`.

## Map

| Node | Contents | When to read |
| --- | --- | --- |
| [integracao.md](cofre/integracao.md) | live parts, mirror rules, states, reveal, pending items | before touching secrets in the cockpit (takes precedence over the design) |
| [desenho.md](cofre/desenho.md) | Anima/zvault/cockpit boundary, component and tokens, model, policy, health, rotation, what not to do | to understand the limits and the why |

General security in [seguranca.md](seguranca.md).
