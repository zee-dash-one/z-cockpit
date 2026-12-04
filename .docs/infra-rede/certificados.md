---
id: cockpit.infra-rede.certificados
title: "Infra: certificates, backup, databases, quotas and limits"
summary: "`tls` collector, registration of `prod` links (no HTTP route), backup, database and quota signals in InfraPulse and the limits of what does not exist. Read when registering a link."
kind: reference
tags: [infra, certificados, tls, backup, quotas]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-28
---

# Infra: certificates and other signals

## Context

**TL;DR:** the `tls` collector only looks at `prod` https links registered via `python -m server.linkreg`; without a link, `na`. Backup, databases and quotas reuse `derive.py`. See [certificates](#certificates), [other signals](#backup-databases-and-quotas-in-infrapulse) and [limits](#limits-and-what-does-not-exist). States in [estado.md](estado.md).

## Certificates

The `tls` collector (1 h) reads **only** `project_links` with `env='prod'` and `https`, of non-archived projects. Without a link, no certificate is monitored and InfraPulse says `na` ("nenhum certificado monitorado", no certificate monitored), never green.

**Link registration: there is no HTTP route.** Verified: no handler writes into `project_links`. For the owner to register by hand:

```
python -m server.linkreg add <slug> <url> [--internal] [--env prod] [--kind deploy] [--label ...]
python -m server.linkreg list [slug]
python -m server.linkreg remove <id>
```

It validates the URL (https; no credentials; no space or control; valid port; up to 2048 characters; without `localhost`, loopback, link-local or reserved IP unless `--internal`; the collector revalidates after resolving the name). Attention: **a `prod` https link also turns on uptime** (`http` collector, every 2 min, one GET request per link) and the project's `uptime` signal.

**Gap and proposal (Hil decides):** create `POST/DELETE /api/projects/{slug}/links` only for the human owner (same pattern as `/api/databases`), with the `linkreg` validation (reusable), `extra="forbid"`, a limit per project and a `note` event on registration. Today the route does not exist because the link also turns on uptime (outbound request) and Hil did not ask for it.

## Backup, databases and quotas in InfraPulse

They reuse `server/derive.py` and the user's scale; freshness is the collector's (`collector_states`):

- `backup`: worst service (`backup_signal`); without an observed backup: `unknown`.
- `bancos`: worst SQLite database (`database_items`); none registered: `na`; a database not yet measured still leaves the state `unknown`.
- `quotas`: worst daily/weekly/monthly window (`quota_overview`); `1m`/`30m` are rate limits and are left out, as in RAG.
- Signal scale turned off by the user: `na` ("sinal desligado na régua", signal turned off in the scale).

## Limits and what does not exist

- No handler probes, resolves a name, opens a socket or executes a command (red test with `getaddrinfo`/`socket` broken).
- No HTTP in the probes, no content reading, no bytes sent.
- Private ranges (10/8, 192.168/16, Tailscale's 100.64/10) are valid targets; loopback and link-local are not.
- Write only by the human owner; an agent with a token only reads.
- Latency is from one measurement per minute: there is no percentile nor history in the API yet (the rows exist in `net_samples`).
- Free tiers, external DNS (the `dns` block of `/api/infra`) and web terminal stay "não monitorado" (not monitored).
