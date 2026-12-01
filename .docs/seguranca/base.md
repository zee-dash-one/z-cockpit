---
id: cockpit.seguranca.base
title: "Security: surface, files, roles and UI writes"
summary: "Exposed surface, user and file permissions, roles (who may do what) and rules for writes coming from the UI. Read to understand the basic limits before any change."
kind: reference
tags: [seguranca, papeis, permissoes]
parent: cockpit.seguranca
status: stable
updated: 2026-12-28
---

# Security: base

## Context

The cockpit's security base: what the service exposes, the `zcockpit` user and its file permissions, the roles and writes coming from the UI. Values are in the code and in `.env`, never here. Authentication in [autenticacao.md](autenticacao.md); jobs in [execucao.md](execucao.md).

## Surface

| Layer | Rule |
| --- | --- |
| Process | listens **only** on `127.0.0.1:9090`; never `0.0.0.0` |
| nginx | `location /cockpit/` in the existing `:443` block; serves the SPA shell and `snapshot.json` (static) and proxies `/cockpit/api/` |
| Network | `allow ${COCKPIT_LAN_CIDR}; allow ${COCKPIT_TAILNET_CIDR}; deny all;` |
| TLS | `${COCKPIT_HOST}` certificate already installed |
| systemd | dedicated system user `zcockpit` (no login); `ProtectSystem=strict`, `ReadWritePaths=/opt/data/z-cockpit` |
| Units | `z-cockpit.service` (HTTP): `IPAddressDeny=any`, `IPAddressAllow=localhost`. `z-cockpit-collect` (collectors): outbound allowed for http/tls. `z-cockpit-runner`: approved jobs |
| Database | `0600` file, owner `zcockpit`, outside Git |

## User and file permissions

The three services run as the system user `zcockpit`. It owns `/opt/data/z-cockpit/` and receives a **read ACL** (`setfacl -m u:zcockpit:rX`), never write, only on the paths the collectors need:

- repositories in `/data/git/z-one/*` (git, `.todo/`, `.docs/`, `docs/adr/`)
- SQLite files registered in `databases` (and their directory, to read `-wal`/`-shm`)
- `${COCKPIT_BACKUP_DIR}` (age of the backups)
- `~/.config/opencode/cron/notifications.db` and the other registered infra databases

MALICE and SIX are people/agents, **not Linux users**: they access through the application and receive no file permission at all.

**Reading docs on request (2026-12-06):** the `GET /api/knowledge/doc` routes are the only API routes that read a file during the request (read only; none writes). The path comes only from the index written by the collector, never from the client; it is refused if absolute, containing `..` or outside the project once resolved; regular file, UTF-8, up to 256 KB. The database stores only metadata and redacted section titles, never the body. Writing docs from the screen (management, phase 2) does not go through the HTTP process: the handler only stores the request and the `docs_write` executor writes it ([conhecimento/gestao.md](../conhecimento/gestao.md)). The management routes also read the `.docs/` files on request, to validate.

Implementation pending items (not decided):

- `docker` collector: `docker ps` requires the `docker` group, which is equivalent to root. Do not give that group to `zcockpit` without Hil's decision.
- `cli/proj` runs as `melchior` and needs to write to `cockpit.db`, which is `0600` owned by `zcockpit`: define whether the CLI writes through the local API or by another path.

## Roles

| Who | Type | May |
| --- | --- | --- |
| `hil` (Hil) | human | everything: read, edit, approve/reject jobs and proposals, administer agents and grants |
| other human user (`users`) | human | only read and request `/api/sync`. No owner power: the only human with power is the id `hil` |
| MALICE, SIX, claude, codex, gemini, opencode | agent | what the agent's grants allow (below); never the human-only actions |

## Writes coming from the UI

- `SameSite=Strict` session cookie and validation of `Origin`/`Referer` against the request host (implemented in `server/auth/csrf.py`).
- Write rate limit: 60/min per IP.
- Methods allowed in nginx: `GET POST PATCH`; everything else `deny`.
- `client_max_body_size 16k`: the write payload is small.
