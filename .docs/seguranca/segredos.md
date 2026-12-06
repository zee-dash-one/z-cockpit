---
id: cockpit.seguranca.segredos
title: "Security: secrets, external databases and what not to do"
summary: "9router exporter, the rule of no secrets in the database, audit, other projects' databases read only, vault (phase 2) and the list of what not to do. Read when handling keys or exposure."
kind: reference
tags: [seguranca, segredos, cofre, 9router]
parent: cockpit.seguranca
status: stable
updated: 2026-12-28
---

# Security: secrets and what not to do

## Context

Rules about secrets: no secret in the database (only names and references), audit in `events`, other projects' databases read only and the phase 2 vault. Includes the 9router exporter (installed on 2026-12-09, timer active). Vault in [cofre.md](../cofre.md); databases in [bancos.md](../bancos.md).

## 9router exporter (OpenRouter per account; 2026-12-06; installed on 2026-12-09)

- Only root can read the 9router usage database, and the column `providerConnections.data` STORES KEYS. That is why the reading is a
  minimal exporter (`deploy/bin/ninerouter-usage-export.py`), as root **only for that**, in its own unit:
  `ProtectSystem=strict`, `ReadWritePaths` only on the snapshots folder, `ReadOnlyPaths` on the volume, `PrivateNetwork`,
  `NoNewPrivileges`, `CapabilityBoundingSet=CAP_CHOWN CAP_DAC_READ_SEARCH`, `MemoryMax`, `CPUQuota`, `ProtectHome`.
  The cockpit (zcockpit) never opens the 9router database and never gains access to the volume.
- Database opened `mode=ro` (fallback `immutable=1`) with `PRAGMA query_only`. A single fixed query; a `set_authorizer`
  DENIES reading any column outside `ALLOWED_READS` (`data`, `email` and keys stay out) and every write/DDL.
  A test fails if the query touches `data`. Nothing leaves with a connection id, e-mail or key; an account name outside
  `[A-Za-z0-9_.-]{1,64}` (e.g. an e-mail) is discarded.
- Output: only inside the allowed folder (resolved path, no symbolic link, simple name), tmp + rename, `0640
  zcockpit`. A read failure or a database with no accounts does not overwrite the previous JSON (it ages and the collector marks it
  `unavailable`).
- The collector reads the JSON as untrusted data: regular file without link, up to 64 KB, strict schema (exact keys,
  types, numeric limits, validated names), `generated_at` not in the future and at most 15 min old; any deviation = no data.

## Secrets

- **No secret in the database.** Only names, paths and references.
- Project environment variables: only a checklist of which ones exist, never the value.
- `.env`, tokens and keys stay outside Git (see `.gitignore`).
- Logs do not print request bodies containing tokens.

## Audit

- `events` records approval, rejection, execution and result, with time.
- `jobs` stores `requested_by`, `approved_by`, `approved_at`.
- Retention of `jobs` and `agent_runs`: 90 days.

## Other projects' databases

- **Read-only** opening: `file:...?mode=ro` + `PRAGMA query_only=ON`.
- The path must be in the `databases` registry; never open a path coming from the request.
- Never `VACUUM`, never a routine `integrity_check`, never a write.
- `quick_check` by size: weekly below 200MB, monthly above 200MB, skipped above 2GB (stays "not verified" instead of hanging the collector).
- A failure to open is recorded as an error, never as green health.

## Secrets vault (phase 2)

- Separate component (`zvault`): its own process, database and key. It never uses `ANIMA_KEYS_SECRET` or Anima's `vault.db`.
- The cockpit stores **only metadata** (`secrets`, `secret_access`); no encrypted value in the cockpit database.
- Two separate keys: the **data key** (`ZVAULT_SECRET`, decrypts) and the **admin key** (derives the `admin_token`). The broker receives only the data key and the `consumer_token`; it **never sees the admin key**.
- The broker talks over a UNIX socket (`/run/z-vault/broker.sock`) with `consumer_token`; writing and rotation are only through the CLI with `admin_token`. The cockpit does not rotate: it shows "rotação vencida" (rotation overdue).
- Locked = the data key left the broker's memory; it only comes back with `zvault unlock` through the CLI. Locked or without a key, the vault fails closed and the screen shows "trancado" (locked), never green.
- `dev` and `homol` may be revealed on screen only by the human owner `hil` with a `local` session (not `stub`, not an agent token, not a loaned session); `homol` requires typing the key name (checked on the server); `prod` is always 403 with the instruction `zvault get` (implemented on 2026-12-05, see [cofre.md](../cofre.md)).
- The revealed value goes to the clipboard with expiry (30 s) and never enters the DOM, `localStorage` or a log; the response is `no-store`.
- The cockpit's `consumer_token` stays in a 0400 file owned by `zcockpit` (`COCKPIT_ZVAULT_TOKEN_FILE`), reread on every use; never in the database, environment, response or log.
- Every read, copy, rotation and refusal writes an audit record without the value.

## What not to do

- Expose `/cockpit/` through Tailscale Funnel.
- Give the cockpit access to `docker.sock` in the HTTP process.
- Let the UI build a job `payload`.
- Store the 9router, Supabase or Convex password in the database.
- Open a project database in `mode=rw` or let the collector write to it.
- Store a secret value in the cockpit database or reuse `ANIMA_KEYS_SECRET`.
- Reveal `prod` in the browser without an explicit decision.

## 9Router management in the cockpit

The 9Router screen uses the administrative API on loopback via the variable COCKPIT_9ROUTER_URL. Access requires Hil's own local session and a valid origin on writes. The cockpit forwards the password and keeps only the panel session in memory until disconnection, expiry or restart. Provider keys are sent directly to the 9Router. They do not come back in the response. Rotation erases the account's approval and test history.

The screen reads only allowed states from the health file of the model radar. The Radar does not receive the cockpit's tokens. The API queries the public catalog over HTTPS. If the source is more than 48 hours old or if the account has ambiguous routing, the probe is blocked. Account confirmation is required for text tests on free offers, with up to three attempts per account on each UTC day. An external update of the account may require a new confirmation.

Combos start in manual mode. The revision is checked before saving. Automatic swapping requires the option to be enabled, two consecutive days of the model being explicitly absent, a candidate approved in the last 24 hours, a difference of at most ten points on the same task and verified capabilities without reduction. Quota, authentication, timeout, empty response, HTTP 503 and an improvement in the ranking do not trigger the swap. Dynamic models with no known limits remain for manual review. The history records the swapped position by the previous and new IDs. To undo, edit the combo and put the old ID back in the same position.
