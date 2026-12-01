---
id: cockpit.cofre.desenho
title: "Vault: zvault design (boundary, model, policy)"
summary: "Boundary between Anima, zvault and cockpit, the zvault component and its tokens, model, per-environment policy, health, rotation, reuse from Anima, threat model and what not to do."
kind: reference
tags: [cofre, segredos, zvault, desenho]
parent: cockpit.cofre
status: stable
updated: 2026-12-29
---

# Vault: zvault design

## Context

Boundary, rules and threat model of the project secrets vault. Where it diverges from the implementation, [integracao.md](integracao.md) applies. The security premises of the vault are in its own repository (`z-vault/.docs/cofre/seguranca.md`).

## Boundary (what stays where)

| Vault | Stores | Scope | Who reads |
| --- | --- | --- | --- |
| Anima (`user_secrets`) | person login: email, password, 2FA | per user | chat and injector |
| **zvault** (new) | project secret: API key, DB URL, admin password | per project + environment | CLI and cockpit broker |
| Cockpit | **metadata only** and audit | per project + environment | the screen |

**They do not share** key, database, process, token or allowlist. They only reuse the pattern. The CUBU vault is per user, limited to 50 secrets of 512 characters and restricted to brain IPs; mixing production secrets in there would increase the blast radius of a chat component.

## The component: `zvault`

Independent Python package, importing nothing from the cockpit. The first consumer is the cockpit; later it can serve `z-cron` and agents.

```
zvault/
  crypto.py     # AES-256-GCM; secret outside the database
  store.py      # SQLite, schema, idempotent migration
  tokens.py     # admin/consumer derivation (HMAC)
  audit.py      # records access without the value
  api.py        # put/get/list/rotate/delete
  broker.py     # UNIX socket: /run/z-vault/broker.sock
  cli.py        # zvault set|get|list|rotate|lock|unlock
  tests/
```

Component rules:

- **Two separate keys**, never in the database or in Git:
  - **data key** (`ZVAULT_SECRET`): encrypts and decrypts the values;
  - **admin key**: only derives the `admin_token`. The broker **never sees** this key.
- Without a data key loaded, the vault **fails closed** (`VaultDisabled`), as in Anima.
- **Locking** (`zvault lock`, or auto-lock on idleness) = the data key leaves the broker's memory. The broker does not reload it on its own; it only comes back with `zvault unlock` through the CLI.
- Where the CLI stores and obtains the two keys (systemd credential, file, typing) is a pending implementation item.
- Own database at `/opt/data/z-vault/vault.db`, `0600`.
- Listing returns **metadata only**; no list route brings a value.
- Two authorities: `admin` (local CLI, writes and rotates) and `consumer` (broker, reads one value at a time).
- Every read records an audit entry with actor, action, result and time — without the value.

### Tokens (separation of powers)

Same pattern as Anima, adapted:

```
admin_token    = HMAC(chave_admin, "zvault-admin-v1")     # CLI, writes and rotates
consumer_token = HMAC(chave_admin, "zvault-consumer-v1")  # handed ready-made to the broker, read only
```

The admin key is **separate** from the data key. The broker receives the data key (to decrypt) and the already derived `consumer_token`; since it never sees the admin key, it cannot derive the `admin_token`. The cockpit can neither write nor rotate: rotation is only through the CLI with `admin_token`.

Known limit: the broker has the data key, so a compromise of the broker process exposes the values it can decrypt. The separation prevents writing and rotation through the broker interface, not reading.

## Model

In **zvault**:

```sql
entries(
  id, namespace, env, key, value_enc, sensitivity,
  created_at, updated_at, rotated_at, last_used_at, rotate_days
)
audit(id, ts, actor, action, namespace, env, key, result)
```

- `namespace` = project slug (`devotio`, `news-portal`…)
- `env` = `dev | homol | prod`
- `sensitivity` = `secret | config | public` (public URL and anon key are not secrets)
- `value_enc` = AES-256-GCM; the value never leaves through listing

In the **cockpit**, a metadata-only mirror (allows health and RAG with the vault locked):

```sql
secrets(
  id, project_id, env, key, provider, ref, sensitivity, required,
  rotate_days, last_rotated_at, last_seen_at, present, notes
)
secret_access(id, secret_id, ts, actor, action, result)
```

`ref` stores the logical path (`z-vault://devotio/prod/STRIPE_SECRET_KEY`), never the value. `present` is `1`, `0` or `NULL` (unknown).

## Environments and policy

| Environment | Reveal on screen | Default rotation | Audit |
| --- | --- | --- | --- |
| `dev` | yes | 365 days | 90 days |
| `homol` | yes, with confirmation | 180 days | 180 days |
| `prod` | **no** by default; CLI/CUBU only | 90 days | 1 year |

Prod is not revealed in the browser: the screen shows presence, age and last use; to get the value, `zvault get <projeto> prod <CHAVE>` in the terminal. The policy is configurable per item, but the default is the safe one.

## Health

| Signal | Green | Yellow | Red |
| --- | --- | --- | --- |
| required key (`.env.example`) | present | — | missing from the vault |
| vault | unlocked and synced | locked | database missing/unreadable |
| rotation | within the deadline | 80–100% of the deadline | expired |
| access | audit recording | — | failure to audit |

`.env` drift (key only in `.env`, `.env` versioned) is **not monitored**: there is no collector and it stays out of scope until a new decision.

A locked vault appears as a **warning**, never as green. The cockpit does not make up state.

## Rotation

Rotation is **only in the `zvault` CLI**. The cockpit has no rotation route, button or job.

1. `zvault rotate <projeto> <env> <CHAVE>` generates a strong value (`secrets.token_urlsafe(32)`).
2. Writes it to the vault and returns only a **fingerprint** (first 4 characters + hash), never the value.
3. The cockpit only reads the metadata (`rotate_days`, `last_rotated_at`) and shows **"rotação vencida"** (rotation expired) when the deadline passes.

## Where it appears

- **Project detail:** **Segredos** (Secrets) tab, grouped by environment, with status and age. No values.
- **Infra & Quotas:** **Cofre** (Vault) block: pending rotations, missing keys, locked vault.
- **Hoje** (Today): alert when a critical secret is missing or expired.

## Reuse from Anima (what to copy and what not)

| Anima part | Reuse | Note |
| --- | --- | --- |
| Encryption at rest + secret outside the database | **yes** | pattern already tested |
| `VaultDisabled` (fail closed) | **yes** | a vault without a key does not operate |
| `inject_token` derived from the base | **yes, adapted** | becomes `admin`/`consumer` |
| Metadata-only listing | **yes** | no list brings a value |
| Audit without the value | **yes** | actor, action, result |
| Tests "value does not appear in the database or in the list" | **yes** | reuse the idea |
| `user_secrets` table | **no** | per-user scope |
| 50/512 limit | **no** | limit per project/environment |
| `SECRET_USERS` by brain IP | **no** | the consumer is a local process |
| Single-use 2FA code | **no** | there is no project 2FA |

## Threat model

1. **An agent with the operator's file access.** Agents run under a normal user and read whatever that user reads. That is why the files at rest only open with Hil's password.
2. **A client on the local network that reaches the cockpit.** The cockpit never holds a value or a key at rest, only reference and metadata.
3. **Exfiltration of the database, the WAL or a backup.** Each value is encrypted with authenticated data tied to project, environment and key; the key file requires the password (scrypt makes brute force expensive).
4. **A compromised broker process.** It has the data key and reads what it can decrypt; without the admin key it neither writes nor rotates. Auto-lock shrinks the window.
5. **Prompt injection asking for values.** There is no read route for an agent and the CLI only delivers a value to a terminal. A secret that went through a chat or a log is treated as burned: rotate it.
6. **Audit tampering.** The hash chain makes the change detectable (`audit verify`).

## What not to do

- Store an encrypted value in the cockpit database.
- Reuse `ANIMA_KEYS_SECRET` or Anima's `vault.db`.
- Let the UI compose a key or value.
- Reveal `prod` in the browser without an explicit decision.
- Log a value, full fingerprint or rotation payload.
- Hand the admin key to the broker or the cockpit.
- Rotate through the cockpit (route, button or job).
