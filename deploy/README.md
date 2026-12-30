# z-cockpit deployment

How the cockpit is installed on the server: units, permissions, how to publish a commit, and how to install, check or
revert each piece. **Every step here changes the server and only runs with Hil's explicit "sim" (yes)**, including a
restart of `z-cockpit.service`.

- [What runs](#what-runs) · [Permissions and files](#permissions-and-files) · [Authentication](#authentication)
- [Publishing a commit](#publishing-a-commit) · [Installing a unit](#installing-a-unit) · [Notes per unit](#notes-per-unit) · [nginx](#nginx)

## What runs

Units are versioned in `deploy/systemd/` and installed in `/etc/systemd/system/`.

| Unit | User | Role |
| --- | --- | --- |
| `z-cockpit.service` | zcockpit | API on 127.0.0.1:9090; `migrate()` on startup |
| `z-cockpit-host-snapshot.timer` (1 min) | root | writes `docker ps`, quota usage and the reduced Tailscale summary to `/opt/data/z-cockpit/host/` (`deploy/bin/host-snapshot.sh`; the quota scripts run as melchior) |
| `z-cockpit-collect.timer` (1 min) | zcockpit | collectors; docker and quotas come from the host snapshot (`COCKPIT_HOST_SNAPSHOT_DIR`); writes `snapshot.json` in `COCKPIT_WWW` |
| `z-cockpit-ninerouter-export.timer` (5 min) | root, no network | minimal export of the usage per OpenRouter account |
| `z-cockpit-tick.timer` (every minute) | zcockpit, no network | routines clock and rule gate; creates jobs, executes nothing |
| `z-cockpit-notify.timer` (second 30) | zcockpit | alert delivery; the only step with outbound network and vault socket access |
| `z-cockpit-runner.timer` (1 min) | zcockpit | `deploy`, `backup` and `restart_service` jobs, only allowlist targets |
| `z-cockpit-script-runner.timer` (1 min) | melchior | `script` jobs, only allowlist targets |
| `z-cockpit-agent-runner@1..5.timer` (1 min each) | melchior, group zcockpit | `run_agent` jobs; five slots, one job each (real limit: `max_agent_jobs`) |
| `z-cockpit-docs-writer.timer` (1 min) | zcockpit, no network | writes the `.docs/` changes approved on the screen, one local commit per change |
| `z-cockpit-git.{path,timer}` (10 min) | melchior | git synchronization of the projects |
| `z-cockpit-skills.{path,timer}` (10 min) | melchior | installation of the agents' skills |
| `z-cockpit-backup.timer` (daily 03:30) | zcockpit | `deploy/bin/backup-db.sh`, 7 copies in `/opt/data/z-cockpit/backups` |

## Permissions and files

- `zcockpit` is in the `zdev` group (read access to `/data/git/z-one`; the units are `ProtectSystem=strict`, so they do not write to the repos). `melchior` is in the `zcockpit` and `zdev` groups.
- `/opt/data/z-cockpit` is `2775` and `cockpit.db` is `660`: the agent runner writes to the database.
- `/opt/data/z-cockpit/producer.token`: `640 zcockpit:zcockpit`, generated on the host, never printed. It is read on each request, so rotating needs no restart:

  ```
  sudo -u zcockpit sh -c 'umask 077; openssl rand -hex 32 > /opt/data/z-cockpit/producer.token'
  ```
- `/opt/data/z-cockpit/script-candidates.json`: inventory shown on the **Scripts** screen (`COCKPIT_SCRIPT_CANDIDATES` changes the path). It lists private paths, so it is never versioned. Without it the screen shows only the configured targets. Regenerate as a user that reads the repositories and the database:

  ```
  COCKPIT_DB=/opt/data/z-cockpit/cockpit.db .venv/bin/python tools/build-script-candidates.py
  ```
- `/etc/z-cockpit/job-targets.json` (root, readable by `zcockpit`; model in `deploy/job-targets.example.json`): closed list of targets for `deploy`, `backup`, `restart_service` and `script`. Without the file, those jobs are rejected (422).
- `/etc/polkit-1/rules.d/50-z-cockpit.rules` (copy of `deploy/polkit/`): `zcockpit` may only `restart` `z-cockpit.service`. Keep it equal to the allowlist.
- `/etc/z-cockpit/cockpit.env`: real values; the names are in `.env.example`.
- The `docker` group is equivalent to root, so no unit gets it: the docker collector reads the host snapshot.

## Authentication

- `COCKPIT_AUTH_MODE=local` and `COCKPIT_AUTH_READS=open` in `/etc/z-cockpit/cockpit.env`. A write without a session or token gives 401.
- Hil's password (Hil types it personally; it never goes through an agent):
  `cd /opt/z-cockpit/app && sudo -u zcockpit env COCKPIT_DB=/opt/data/z-cockpit/cockpit.db /opt/z-cockpit/venv/bin/python -m server.auth.cli set-password hil`
- Login at `/cockpit/login/` (`web/login/`), `zc_session` cookie (`Secure`, `HttpOnly`, `SameSite=Strict`).
- Agent tokens in `/etc/z-cockpit/agent-tokens/<agente>.token` (`600 melchior`), used as `Authorization: Bearer $(cat ...)`.

## Publishing a commit

| Script | What it does |
| --- | --- |
| `deploy/bin/deploy.sh <commit>` | installs `server`, `db`, `zk`, `web` and the root files from `git archive <commit>` in `/opt/z-cockpit/app` and **restarts** `z-cockpit.service` |
| `deploy/bin/publish-front.sh <commit>` | replaces `www/app`, `www/lib`, `www/login`, `www/config` and `www/revisao` (without `test/`); does not restart the API |

The front end is live only after `publish-front.sh`; `deploy.sh` alone does not publish it. Neither updates `/opt/z-cockpit/bin`: see [host scripts](#host-scripts).

**From the report of a run.** `server/delivery_actions.py` proposes `publish_front`, `install_cockpit` or `restart_cockpit` from the commits the server itself checked (never from the agent's text). The button (`POST /api/jobs/{id}/actions/{action_id}`, only `hil` with a session) creates a normal job, approved with the double confirmation of `deploy`/`restart_service`. A duplicate is rejected (409).

**Target in the allowlist.** The object form records the publication in `deploys`; the old form (only the path) runs but does not record:

```json
{"deploy": {"z-cockpit": {"script": "/opt/z-cockpit/bin/deploy.sh", "project": "z-cockpit", "env": "prod", "revision": true}}}
```

- `project` is the slug registered in the cockpit; `env` is `homol` or `prod`. They never come from the job payload.
- `revision: true` authorizes the payload to carry `commit` (lowercase hex sha, 7 to 40), passed as the last argument of the script. Without it, `commit` gives 422.
- The script prints, on its own line and **at the beginning**, `z-cockpit-deploy-commit: <sha>` (the last line counts; the runner keeps only the first 1 MB of the output). Without it, the "main à frente de prod" (main ahead of prod) alert has nothing to compare.

### Host scripts

`/opt/z-cockpit/bin` and `/opt/z-cockpit/lib` are separate from the application. After changing something in `deploy/bin/` or `deploy/lib/`:

```
sudo install -m 755 -o root -g root deploy/bin/<script> /opt/z-cockpit/bin/
sudo install -m 644 -o root -g root deploy/lib/* /opt/z-cockpit/lib/
```

`promover-reserva.sh` runs the promotion script of another project. This repository is public, so that path stays on the host, in `/etc/z-cockpit/promover-reserva.target` (one absolute path, readable by the runner user). Without the file, the script exits with 2 and publishes nothing. Never run it as a check: with a pending change it publishes to production.

`extract-tar.py` extracts the `git archive` without GNU tar, which fails with `RestrictSUIDSGID=yes`.

Changed something in `zk/`? `sudo python3 deploy/zk-sync.py --host` checks and updates all copies (see `.docs/conhecimento/ferramentas.md`).

## Installing a unit

The same steps apply to every `<unit>` of the table:

1. `sudo cp deploy/systemd/<unit>.{service,timer} /etc/systemd/system/` and `sudo systemctl daemon-reload`
2. One-off test, without the timer: `sudo systemctl start <unit>.service` and `journalctl -u <unit>.service -n 30` (most print a one-line JSON). If `SystemCallFilter` or a capability blocks something, the journal shows it; loosen only what is necessary.
3. Enable: `sudo systemctl enable --now <unit>.timer`

**Revert:** `sudo systemctl disable --now <unit>.timer` and remove the files. Database rows, routines, alerts and approved jobs stay where they are.

**First installation of the API:** code in `/opt/z-cockpit/app` (including `zk/`, without which the API does not start), venv in `/opt/z-cockpit/venv` and `/etc/z-cockpit/cockpit.env`. Check: `cd /opt/z-cockpit/app && /opt/z-cockpit/venv/bin/python -c 'import zk, server.app'`.

## Notes per unit

### Collectors

- Check with `curl -s 127.0.0.1:9090/api/collect/status`: every collector `ok` after the first cycle.
- `zcockpit` needs to read the repositories and `notifications.db` (`COCKPIT_NOTIFICATIONS_DB`). Optional paths: `COCKPIT_AGENT_CONTROL`, `COCKPIT_RATE_LIMITER`, `COCKPIT_DOCKER_MAP` (`project=container`).
- The http collector rejects hosts that resolve to loopback or link-local. To monitor a local service on purpose: `UPDATE project_links SET internal = 1 WHERE id = ?` (decision by Hil, per link).

### Job runner

- Optional variables, with their defaults in the code: `COCKPIT_PRODUCER_TOKEN_FILE`, `COCKPIT_JOB_TARGETS_FILE`, `COCKPIT_JOB_LOG_DIR`, `COCKPIT_AGENT_FALLBACK`, `COCKPIT_SYSTEMCTL`, `COCKPIT_JOB_TIMEOUT_<KIND>` (seconds).
- The unit uses `NoNewPrivileges`, so `sudo` does not work inside it: restarting goes through polkit.
- `ReadWritePaths` includes `/opt/z-cockpit/app` because `deploy.sh` writes there.

### Routines clock (`z-cockpit-tick`)

- One pass only reads and writes the database. What executes is the runner. Without a registered routine, it does nothing.
- Containment: `CPUQuota=25%`, `MemoryMax=192M`, `PrivateNetwork=yes`, `/run/z-vault` inaccessible.
- Three harmless example routines: `python -m server.routines_cli seed-examples` (and `remove-examples`), as `zcockpit` with `COCKPIT_DB` set.

### Alert delivery (`z-cockpit-notify`)

- Checks the clock (`relogio.parado` alert if the last tick is past the deadline), reserves up to 20 deliveries and fetches each channel's secret from the vault **by reference**. Timeout of 10 s per delivery, 40 s in total.
- A channel is born disabled: store the secret with `zvault set`, register it, test with `POST /api/alert-channels/{id}/test` and enable with `PATCH`.

### OpenRouter usage (`z-cockpit-ninerouter-export`)

- Opens the 9router database read-only (`mode=ro`, falling back to `immutable=1`), reads only account name, `isActive` and counts, and writes `ninerouter-openrouter.json` (`0640 zcockpit`, atomic). It never reads keys or e-mails.
- The limit is 1000 requests per account per day, editable in `quota_contas` (`/api/alerts/settings`, `nome` = account name in lowercase, e.g. `openrouter_main`).
- After a revert, the JSON ages and the collector goes to `unavailable`.

### Docs writer (`z-cockpit-docs-writer`)

Design in `.docs/conhecimento/gestao.md`.

- **Writable repositories:** `COCKPIT_DOCS_WRITE_REPOS` in `/etc/z-cockpit/cockpit.env` (slugs separated by commas, or `*` for every registered project; without it nothing is writable) **and** the `ReadWritePaths` of the unit. `z-cockpit-docs-writer.service.d/todos-projetos.conf` opens the unit to all projects. Each repository must be directly in `COCKPIT_REPOS_BASE`.
- **Group:** what `zcockpit` creates is `zcockpit:zdev`. If the repository owner is not in `zdev`, the runner refuses (`repositorio`), because the owner would lose write access: `sudo usermod -aG zdev <usuario>`.
- **If the unit dies midway**, `.docs/` is left with an uncommitted change and the next jobs fail `sujo` until Hil checks (`git -C <repo> status -- .docs`).
- An applied change is undone with `git revert <commit>`; the event `knowledge.change.applied` says which one.

## nginx

- Locations in `deploy/nginx/cockpit-locations.conf`. They pass through `Cookie`, `Authorization` and `Origin`, set `X-Real-IP`, `X-Forwarded-Host` and `X-Forwarded-Proto`; without them login breaks.
- The blocks also live in the host's nginx template. Changed them here? Change the template too, or the next regeneration removes `/cockpit/`.
- `LAN_CIDR` in the file is a placeholder for your local network. Reapply (idempotent, with a copy, `nginx -t` and restore on failure): `COCKPIT_LAN_CIDR=<your LAN, e.g. 192.0.2.0/24> bash deploy/nginx-cockpit.sh`.
- `/cockpit`, `/cockpit/` and `/cockpit/index.html` respond 301 to `/cockpit/app/`.
- Limits: `client_max_body_size 16k`, and `64k` in `/cockpit/api/knowledge` for the docs editor (no trailing slash in that location, otherwise `?query` requests receive a 301). `limit_except` blocks `OPTIONS` and `TRACE`.
