---
id: cockpit.bancos
title: "Databases per project"
summary: "How the cockpit measures the health of project databases (SQLite): signals, bands, safe opening, curated registry, monitoring modes and pitfalls. Read when working on databases."
kind: reference
tags: [bancos, sqlite, saude, coletor]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Databases per project

## Context

The cockpit tracks the databases each project uses: health, size and what matters to avoid being surprised.

**TL;DR:** the real database is measured, not the dev copy (`scope`). See [what is measured](#what-is-measured-sqlite), [health](#health), [implementation](#what-is-implemented-task-06), [safe opening](#how-it-opens-safe), [registry](#curated-registry-not-blind-scanning) and [monitoring mode](#monitoring-mode-per-database-2026-12-03).

## Principle

**Measure the real database, not the development copy.** Several projects keep a local SQLite, but production lives elsewhere (Convex, Supabase, D1). The `scope` field separates the two and the cockpit never reports the local copy as production health.

## What is measured (SQLite)

| Signal | How | Why |
| --- | --- | --- |
| total size | `size(db) + size(-wal) + size(-shm) + size(-journal)` | grows without anyone seeing |
| 24h / 7d growth | derived from the `db_stats` history | detect an anomaly before the disk fills up |
| fragmentation | `freelist_count / page_count` | dead space; candidate for `VACUUM` |
| journal mode | `PRAGMA journal_mode` | a badly configured WAL explains locks |
| WAL size | `-wal` file | giant WAL = delayed checkpoint |
| last write | mtime of `db` and `-wal` | stalled database or dead app |
| integrity | `PRAGMA quick_check` | silent corruption |
| schema drift | hash of `sqlite_master` + `user_version` | unexpected migration after deploy |
| open time | measured in the collector | lock or bad I/O |
| last backup | cross-checked with the `backups` table | database without a copy |
| budget | `budget_mb` in the registry | alert before it is exceeded |

The collector does not read table data: only the catalog (`sqlite_master`, `sqlite_stat1`) and pragmas. Rows are only read by the screen, at the owner's request (see [reading data from the screen](#reading-data-from-the-screen-2026-12-11)).

## Health

| Signal | Green | Yellow | Red |
| --- | --- | --- | --- |
| opens | opens in <200ms | opens in >1s | does not open / locked |
| `quick_check` | ok | did not run in the window (weekly <200MB, monthly >200MB) | error |
| size | <80% of budget | 80–100% | >100% |
| 24h growth | <10% | 10–25% | >25% and >50MB |
| fragmentation | <15% | 15–30% | >30% |
| WAL | <32MB | 32–128MB | >128MB |
| last write (production) | <7d | 7–30d | >30d |
| backup | <3d | 3–7d | >7d |

The database enters the project's **Operação** (Operation) RAG: the worst database rules.

## What is implemented (task 06)

Bands **set by the user** (`database` scale in `/cockpit/config/`; none is fixed in the code). The project's `db.health` signal is the worst among its SQLite databases:

| Condition | Level | Scale field (default) |
| --- | --- | --- |
| file absent, does not open, locked, WAL without `-shm` and without permission to create it | red | - |
| `quick_check` failed | red | - |
| total size (db+wal+shm) above the budget danger level (`budget_mb`) | red | `danger_budget_pct` (100) |
| between budget warning and danger | yellow | `warn_budget_pct` (80) |
| WAL above the limit | yellow | `wal_warn_mb` (64) |
| free pages / total above the limit | yellow | `freelist_warn_pct` (25) |
| no collection, collector stopped or never ran, signal disabled | `unknown` (never green) | `enabled` |

`quick_check` window: below `quick_check_large_mb` (200) every `quick_check_small_days` (7); above that every `quick_check_large_days` (30); above `skip_check_above_mb` (2048) never ("não verificado", not verified). A clock that goes back counts as an overdue window. A check request (`POST /api/databases/{id}/check`) forces it, except above the skip limit. The health table above (growth, fragmentation in 3 bands, last write, backup) is the planned complete view; for now only the rows of this section apply.

Collection: `server/collectors/sqlite.py` (15 min). Opens only with `file:<path>?mode=ro`, with `query_only=ON` and `busy_timeout=1500`, at a single point (`open_ro`). It rejects a symlink, FIFO, directory, empty file and file without the SQLite header before opening. Each database that fails becomes an `ok=0` row with the message; a bad database does not take down the others and the cycle stops at 45 s. A new `schema_hash` generates a `note`/`warning` event with the database and the truncated hashes (schema names never go into the text). `db_stats` retention: 30 days detailed, then one sample per day up to 1 year (rows with a `quick_check` result stay).

Registry: `python -m server.dbreg {scan|add|list|remove}` or `POST/DELETE /api/databases` (only the human owner). `scan` only lists (ignores artifact folders and symlinks) and never writes.

Known limits: there is a window between the file type check and the opening (a FIFO swapped in at that instant would block only the collector thread, which the runner abandons at the 60 s timeout). The WAL is added to the size; the `-journal` is not.

## How it opens (safe)

- URI `file:/caminho?mode=ro` and `PRAGMA query_only=ON`.
- `busy_timeout=1500`; never wait longer than that.
- **Never** `mode=rw`, `VACUUM`, routine `integrity_check` or writes of any kind.
- Weekly `quick_check` for databases below 200MB; monthly above 200MB. Skips above 2GB and records "não verificado".
- The collector runs as `zcockpit` with a read-only ACL on the file and the directory (see [seguranca.md](seguranca.md)).
- If it does not open (lock, missing `-shm`, permission), writes `ok=0` with the error. **Never invents green.**

## Curated registry, not blind scanning

The collector reads an explicit list. No scanning the disk and auto-registering.

```bash
proj db add devotio .data/devotio.sqlite --engine sqlite --scope local --role app
proj db add news-portal data/prices.db --engine sqlite --scope local --role analytics
proj db scan          # only lists candidates, never writes
```

`scan` ignores `node_modules`, `.git`, `.mypy_cache`, `.wrangler`, `.turbo`, `dist`, `backups`, `venv` and tool caches.

## Non-SQLite engines

For `d1`, `convex`, `supabase`, `postgres` and `outro` there is no file to measure. The cockpit shows:

- link to the provider's dashboard
- free tier usage, when the `quotas` collector already knows it
- explicit state **"não monitorado"** (not monitored) when there is no data

Never mark as green what has not been measured.

## Where it appears

- **Project detail:** "Bancos" (Databases) section with size, growth, WAL, integrity, last backup.
- **Infra & Quotas:** summed total, the 5 largest, weekly growth, corrupted, without backup.
- **Hoje** (Today): alert when a critical database turns red.

## Pitfalls

- A WAL database opened in `mode=ro` may need to create `-shm`; if the directory does not allow it, report it instead of failing silently.
- A database on SMB/NFS has odd locking; measure, do not fix.
- `quick_check` on a large database consumes I/O; hence the weekly (<200MB) / monthly (>200MB) window and the skip above 2GB.
- Counting `.wrangler/` or `.mypy_cache` as a project database is noise.
- The local copy proves nothing about production.

## Monitoring mode per database (2026-12-03)

| `databases.monitor` | What the collector does |
| --- | --- |
| `full` (default) | opens in `mode=ro`, measures pages, schema and runs `quick_check` in the scale's window |
| `metadata` | only `lstat` of the file, the `-wal` and the `-shm` (size and last write). **Never opens or reads the database**, not even the header. For sensitive databases (e.g. CUBU's `anima.db`) |

In `metadata` mode, if `zcockpit` has no access to the folder, the numbers come from the host snapshot
(`db-meta.tsv`, written by root in `host-snapshot.sh`, also only with `stat`). This way `zcockpit` receives
no permission at all on the database folder. Registration: `dbreg add <caminho> --metadata-only` or
`"monitor": "metadata"` in the API.

A 0-byte file is accepted in the registry and appears **yellow, "vazio: candidato a limpeza"** (empty: cleanup candidate). It is never
opened, because opening would create a new database (decision by Hil: it is good to know these files exist).

## Reading data from the screen (2026-12-11)

**Decision by Hil:** see the databases and read and filter the content, read-only. In `#/bancos`, the database name opens the document window (`z-docedit`) with **Resumo** (Summary: what the collector measured) and **Dados** (Data: table with header, sorting, filter and pages).

Rules (`server/dbview.py`, routes `/api/databases/{id}/tables`):

- Only the logged-in owner. An agent receives 403, without login 401.
- Opens through the same `open_ro` as the collector, with the same rejections (symlink, empty, no header). A `metadata` database is never opened.
- Columns with a secret-like name (senha, token, TOTP, chave, cifrado, cookie, salt) come out as `••••` and are left out of the filter and the ordering. **Limit:** the criterion is the column name; a secret stored in a generic column (`value`) appears.
- Filter and ordering run over the whole table, on the server; a query is interrupted at 2 s.
