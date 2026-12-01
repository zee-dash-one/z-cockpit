---
id: cockpit.cofre.integracao
title: "Vault: implemented integration (zvault phase 3)"
summary: "What is live since 2026-12-05: broker client, token, vault collector, metadata mirror, states, reveal and pending items. Read before touching secrets in the cockpit."
kind: reference
tags: [cofre, segredos, zvault, reveal]
parent: cockpit.cofre
status: stable
updated: 2026-12-28
---

# Vault: implemented integration (zvault phase 3, 2026-12-05)

## Context

How the cockpit talks to `zvault` today: metadata only in the database, reveal only for `hil` with a local session, `prod` never in the browser. Where it diverges from the [design](desenho.md), this node applies. The source of the vault design is the `z-vault` repository.

## Parts

**Live since 2026-12-05** (broker installed, token delivered, collector green). **Step-by-step tutorial to create the vault, install the broker, unlock and connect the cockpit: `z-vault/.docs/tutorial.md`** (<https://github.com/zee-dash-one/z-vault/blob/main/.docs/tutorial.md>). Decisions in `z-vault/.docs/cofre.md` ("Implementação da fase 3", phase 3 implementation). Where the [design](desenho.md) diverges, this document applies: the cipher is AES-256-GCM (not Fernet), the fingerprint is an 8-hex HMAC and the one who reveals is the human owner `hil`.

| Part | Where | What it does |
| --- | --- | --- |
| Broker client | `server/vault_client.py` | broker protocol without importing `zvault`; before sending the token it checks a real socket, a closed directory and the process owner (`SO_PEERCRED`) |
| Token | `COCKPIT_ZVAULT_TOKEN_FILE` | 0400 file of `zcockpit`, base64 of 32 bytes, reread on each use; missing = vault "não configurado" (not configured); open, symlink or invalid = fail closed (fixed message, nothing sent to the broker) |
| Socket | `COCKPIT_ZVAULT_SOCKET` | default `/run/z-vault/broker.sock` |
| `vault` collector | `server/collectors/vault.py`, every 15 min | broker `meta` operation; writes only metadata to `secrets`; state in `collector_runs.detail.vault` (`open`, `locked`, `not_configured`) |
| `secrets` signal | `server/derive.py` | enters the project's Operation (RAG) |
| **Segredos** (Secrets) tab | `#/portfolio/<slug>/segredos` (`web/app/lib/secrets-view.js`) | per environment: status (icon + color + words), value age, last use, deadline; prod shows the `zvault get` command; recent accesses |
| Vault in Infra & Quotas | `cofre` item of the summary (**Em alerta** (In alert) strip), **Cofre: pendências** (Vault: pending items) card and `#/infra/cofre` tab | vault state, missing required keys, rotation expired and close to the deadline |
| **Hoje** (Today) | `GET /api/today` → `secret_alerts` | alert **Segredo crítico** (Critical secret) |
| Reveal | `POST /api/projects/{slug}/secrets/{id}/reveal` | see below |

## Mirror rules

- `present=1`: the key is in the vault at the last open read. `last_rotated_at` = last value change (zvault `updated_at`: `set` or `rotate`); `last_used_at` = last `get` in the vault; `last_seen_at` = last collector read.
- **Required key:** variable name in `.env.example` of the project repository (`project_access.local_path`) **that is already in the vault in at least one environment of the project**. Only the name is read; the example value never goes to the database. It then becomes expected in every environment where the project has some key in the vault; missing in one of them = row with `present=0`, `required=1` (red). A name from `.env.example` that is in no environment of the vault (for example `PORT`, paths, CIDRs) generates no row: the cockpit does not distinguish configuration from secret by name.
- A key that left the vault and is not required: `present=0`, `required=0` (no data, never green).
- Locked vault: the mirror does not change (last open read) and the state becomes a warning; the project signal stays at least yellow.
- Listing that changes size in the middle of pagination: run fails and nothing is marked as missing.
- A project whose slug is not a valid zvault namespace (has `.` or `_`): ignored and counted in `detail.skipped_projects`.
- **Critical** (for Today): required key, or a `prod` `secret`. Alerts when red (missing or rotation expired).
- Rotation only for `sensitivity=secret`: `idade / rotate_days` (age / rotate_days) against the `secrets_rotation` ruler (default warning 80%, danger 100%; expired = above danger). `config` and `public` have no deadline.

## Vault state

| Situation | State | Screen |
| --- | --- | --- |
| no `COCKPIT_ZVAULT_TOKEN_FILE` | `na` | "cofre não configurado" (vault not configured), neutral |
| collector never ran | `unknown` | "sem dado" (no data) |
| broker missing, unsafe socket, invalid or refused token | `failed` | failure (×) |
| locked | `ok` + yellow | "cofre trancado" (vault locked) (△), never green |
| open | `ok` + worst level of the secrets | green only with nothing pending |

## Reveal

- Only the human owner `hil`, with a session from the `local` provider. Refused (403) in `stub` mode, with an agent token, another human user and a borrowed session (`grant-session`). Writing with a cookie goes through the `Origin` check.
- `dev`: direct. `homol`: body `{ "confirm": "<CHAVE>" }` with the exact name of the key; without it, 409. `prod`: always 403 with `zvault get <slug> prod <CHAVE>`, before any conversation with the broker.
- Only for a row present in the mirror; locked vault = 423; broker unavailable = 503; key disappeared = 404. Fixed messages, never the value.
- Response with `Cache-Control: no-store`. The screen puts the value **only** on the clipboard and **tries** to clear it after 30 s (`writeText("")`; the browser may refuse if the tab is not in focus, and then the value stays until overwritten); never in the DOM, `sessionStorage`, `localStorage` or console. Without the clipboard API: error, with no alternative.
- Known limit: the copy happens after the `fetch` (and, in homol, after the dialog). Browsers that require the write inside the user gesture (Safari/iOS, not verified) may refuse; the way to fix it is `navigator.clipboard.write([new ClipboardItem({"text/plain": promessa})])` started synchronously on the click.
- Every request that reaches a secret writes `secret_access` (`reveal`, `ok`/`denied`/`error`, actor `human:hil`), without the value. The missing confirmation in homol (409) does not write.

## Pending items

- Deploy: decisions of zvault phase 2 (broker user, `/run/z-vault`, systemd unit), token file and `cockpit.env`; the `z-cockpit` and `z-cockpit-collect` units need the `zcockpit` group on the socket. Restarting requires Hil's "yes".
- Reveal depends on nginx passing on cookie and `Origin` (pending item of [seguranca.md](../seguranca.md)).
- The HTTP unit (`z-cockpit.service`) is not in `deploy/systemd/` of this repository: check on the host whether it allows `AF_UNIX` and reading `/etc/z-cockpit/` (`z-cockpit-collect.service` already has `RestrictAddressFamilies=... AF_UNIX`).
- Retention of `secret_access` (90 days / 180 days / 1 year per environment, as in the policy table) is not implemented.
- Clipboard in mobile browsers (see Reveal).
