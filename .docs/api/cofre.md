---
id: cockpit.api.cofre
title: "API: secrets (zvault vault)"
summary: "Listing of project secret metadata and reveal (only `hil`, local session). Read when working with the vault through the API."
kind: reference
tags: [api, cofre, segredos, reveal]
parent: cockpit.api
status: stable
updated: 2026-12-28
---

# API: secrets (zvault vault)

> **TL;DR:** Routes: `GET /api/projects/{slug}/secrets` and `POST /api/projects/{slug}/secrets/{id}/reveal`. Design in [cofre.md](../cofre.md).

## Context

Only metadata in the database; the value only comes out through reveal, restricted to the human `hil` with a `local` session. Part of the API reference: index in [api.md](../api.md).

## Secrets (zvault vault, phase 3)

Metadata only; no value is stored in the database. Design in [cofre.md](../cofre.md).

`GET /api/infra` → `cofre`: `{state, level, vault, reason, observed_at, age_s, counts{total, present, missing_required, overdue, near_due}, attention[até 10: project, env, key, level, reason]}` (até 10 = up to 10; it used to be "não monitorado" (not monitored)).

### `GET /api/projects/{slug}/secrets`

`{ sampled_at, project, vault, signal, items, access, can_reveal, reveal_refusal, clipboard_ttl_s }`, with `Cache-Control: no-store`. `vault`: vault state (the observation's `state` and `vault`: `open|locked|not_configured|error|unknown`). Each item: `id, env, key, ref, sensitivity, required, present, rotate_days, last_rotated_at, last_used_at, last_seen_at, rotation {pct, due_at, days_left, overdue}, level, reason, critical, reveal ("yes"|"confirm"|"cli")` and, in prod, `cli` with the `zvault get` command. `access`: the 20 most recent accesses (`ts, actor, action, result, env, key`).

### `POST /api/projects/{slug}/secrets/{id}/reveal` (only the human `hil`, `local` session)

Optional body `{ "confirm": "<CHAVE>" }` (required in `homol`, staging). Responds `{ env, key, value, clipboard_ttl_s }` with `no-store`. **403** in `prod` (detail with `zvault get <slug> prod <CHAVE>`), in `stub` mode, for an agent, another human or a borrowed session; **409** without confirmation in homol or key absent from the vault; **423** vault locked; **503** broker or token unavailable; **404** secret of another project or vanished key. Every result (except the confirmation 409) writes `secret_access`. There is no rotation route: rotation is `zvault rotate` in the terminal.
