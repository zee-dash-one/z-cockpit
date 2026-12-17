---
id: cockpit.conhecimento.cotas-calculo
title: "How quotas are calculated in z-cockpit"
summary: "Sources, precedence, percentages, severity, windows, accounts per provider, rate limiting, Codex paid/free, OpenCode, Grok, 9router, cota.agente detector, quota_overview, Hil's config."
kind: reference
tags: [conhecimento, cotas, agent-control, rate-limiter, opencode, codex, openrouter, alertas]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-29
---

# How quotas are calculated in z-cockpit

## Context

> **Single source of truth:** this document describes the behavior in force in the code (`server/collectors/quotas.py`, `server/alert_detectors.py`, `server/derive.py`, `server/codex_quota.py`, `deploy/bin/agent-control.sh`, `deploy/bin/rate-limiter.sh`, `server/collectors/ninerouter.py`). Do not duplicate values here; check the source.

## Overview

The cockpit measures host usage from these sources:

1. `agent-control.sh` — local counters per agent/unit/period (`/opt/data/MALICE/agent-control/`)
2. `rate-limiter.sh` — 1m/30m sliding windows per agent/unit (`/opt/data/MALICE/rate-limits/`)
3. `opencode-usage.py` — snapshot of the OpenCode SQLite database (`~/.local/share/opencode/opencode.db`), via `host-snapshot.sh`
4. `grok-usage-report.py` and `agy-usage-report.py` — consumption of the Grok and AGY accounts
5. `ninerouter-usage-export.py` (root) — exports 9router usage to `/opt/data/z-cockpit/host/ninerouter-openrouter.json`
6. `claude-usage.py` — sums the Claude Code transcripts (`~/.claude/projects`), via `host-snapshot.sh` (`claude-usage.json`)

The `quotas` collector (5 min) validates strictly and writes to `quotas`:
- `provider` = `<agente>:<unidade>` or `<provedor>-<conta>:<unidade>` (e.g. `openrouter-a:requests`)
- `window` = `5h` | `daily` | `weekly` | `monthly` | `1m` | `30m`
- `used`, `lim`, `ts`

## Sources per agent

| Agent | Primary source | Windows | Limit (`lim`) | Notes |
|---|---|---|---|---|
| **Codex** | `agent-control.sh` + `codex-quota.json` | daily/weekly/monthly | local `limits.conf` **or** paid account windows (5h/weekly) | If paid (`codex_quota.account_is_paid`), discards `codex:*` from `agent-control` |
| **Claude Code** | `claude-usage.py` (transcripts; real usage, includes sessions outside the cockpit) | daily/weekly/monthly | weekly: `limits.conf`; daily/monthly uncapped | Tokens = input + cache creation + output; cache reads do not count. Without the snapshot, the `agent-control.sh` counter applies |
| **OpenCode** | `opencode-usage.py` (snapshot) | daily/weekly/monthly | `NO_CEILING = 999_999_999` (uncapped) | Replaces `opencode:*` from `agent-control`; `free_hits` in `daily` |
| **Gemini** | `agent-control.sh` | daily | `limits.conf` | |
| **agy** | `agy-usage-report.py --json` | 5h/weekly | 10000 (hundredths of %) | `agy:gemini` and `agy:3p`; see `cockpit.agy-quotas` |
| **OpenRouter** | `ninerouter` (9router) | daily | `quota_contas` (Hil) or 1000 req/day/account | 1 row/active account: `openrouter-<conta>:requests`; the total does not alert |
| **Grok** | `grok-usage-report.py --json` | weekly/monthly | `GROK_LIM = 10_000` (hundredths of %) | Only `kind=plan`; `used` = hundredths of the % |

## Precedence (one source per provider/window)

In `quotas.run()`:
1. **OpenCode** beats `agent-control` for `opencode:*` → removes `opencode:*`
2. **Claude** beats `agent-control` for `claude:*` (inherits the weekly cap from `limits.conf`)
3. **Grok** beats `agent-control` for `grok:plan` → removes `grok:plan`
4. **AGY** beats `agent-control` → removes `agy:tokens` and `agy:requests` (the `1m`/`30m` rate remains)
5. **Codex paid account**: if `codex_local_applies() == False`, removes `codex:*` (daily/weekly/monthly)

> Principle: one source of truth per provider/window.

## Percentage and severity

```
pct = 100.0 * used / lim
```
- `lim <= 0` or `lim >= NO_CEILING` → **uncapped** → ignored
- null `used`/`lim` → ignored

Severity by the `thresholds.quota` scale (`alert_settings`):
- `warn_pct` (e.g.: 70) → warning (yellow)
- `danger_pct` (e.g.: 90) → critical (red)
- `enabled` turns it on/off
- Function: `thr.level_asc(pct, warn_pct, danger_pct)` → `GREEN` | `YELLOW` | `RED`

Same scale: Quotas panel, `cota.agente` detector, `quota_overview` (RAG).

## Alert windows (`quota_alert_windows`)

Config in `alert_settings` (Configuration UI):
```json
{
  "padrao": ["weekly", "monthly"],
  "por_provedor": {
    "openrouter": ["daily"], "codex": ["weekly", "monthly"],
    "claude": ["weekly"], "gemini": ["daily"], "agy": ["weekly"]
  }
}
```
- The `cota.agente` detector only alerts on the configured windows of the base provider.
- OpenRouter (per account): window = base provider (`daily`).

## Registered accounts (`quota_contas`)

Only OpenRouter today:
```json
{"provedores": {"openrouter": {"unidade": "requests", "contas": [{"nome": "a", "limite": 1000}]}}}
```
- Row: `openrouter-a:requests` (provider includes the account)
- Limit = the account's registration
- Active account outside the registry → collector limit (`DEFAULT_LIMITS["openrouter"] = 1000`)
- Inactive account → "encerrada" (closed) row (nulls) → alert resolves
- Total `openrouter:requests` **never alerts**

## Rate limiting (1m/30m)

Separate from quotas. Source: `rate-limiter.sh` (`/opt/data/MALICE/rate-limits/`).
- Sliding windows (timestamps, clears > window)
- Limits hardcoded in the script (`RATE_LIMITS` per agent/unit/window)
- E.g.: `codex_requests_1m=5`, `codex_requests_30m=100`
- The collector writes `window = "1m"` and `"30m"`
- **They do not use `thresholds.quota`** — they are rate, not quota. The detector ignores `1m`/`30m`.

## Codex: paid vs. free account

File: `server/codex_quota.py`
- **Paid** = `codex-quota.json` has current 5h (300min) and weekly (10080min) windows (`resets_at > now`), the latest up to 7 days (`PAID_MAX_AGE`)
- **Free** = monthly limit only
- `codex_local_applies(dir, now)` → `True` if free (local cap); `False` if paid (account windows)
- `without_local_codex(rows, ...)` removes `codex:*` (daily/weekly/monthly) when paid
- Source and access: [Codex quotas](../codex-quotas.md)

## OpenCode: no published cap

Doc: `cockpit.opencode-quotas` (zk).
- Zen does not publish a free limit; only data point: `provider.free-limit` (error 429)
- Go plan: 5h (20%), weekly (50%), monthly. **Values in $ not published**
- Cockpit: `lim = NO_CEILING` → no color by %; the detector does not alert
- Open decision: optional daily cap set by the user

## Grok: % in hundredths

See `cockpit.grok-quotas`.

## 9router / OpenRouter

**Exporter** (`deploy/bin/ninerouter-usage-export.py`, root, 5min):
- Reads `usageHistory` from 9router (`provider=openrouter`, status `ok/success`)
- Counts per active account (`isActive`) and UTC day (OpenRouter cutoff)
- Generates `/opt/data/z-cockpit/host/ninerouter-openrouter.json` (`v:1`, `accounts: [{name, active, today, days}]`)

**Collector** `ninerouter` (5min):
- Validates 64KB, schema, age ≤15min
- Writes `provider=openrouter-<conta lower>:requests`, `window=daily`, `used=hoje UTC`, `lim=quota_contas` or 1000
- Inactive → "encerrada" (closed) row (nulls)

## `quotas` table

```sql
CREATE TABLE quotas (
  id INTEGER PRIMARY KEY,
  provider TEXT NOT NULL, window TEXT NOT NULL, ts TEXT NOT NULL,
  used INTEGER, lim INTEGER,
  UNIQUE(provider, window, ts)
);
```

## Key queries

**Latest per provider/window** (detector, `quota_overview`):
```sql
SELECT q.provider, q.window, q.used, q.lim
FROM quotas q JOIN (
  SELECT provider, window, MAX(id) mid FROM quotas
  WHERE window NOT IN ('1m','30m') GROUP BY provider, window
) m ON m.mid = q.id
```

**Rate (1m/30m):**
```sql
SELECT * FROM quotas WHERE window IN ('1m','30m') ORDER BY ts DESC;
```

## `cota.agente` detector (`alert_detectors.py::detect_quota`)

1. `quotas` collector not `ok` → `None` (keep)
2. `thresholds.quota.enabled == False` → empty
3. Reads `quota_alert_windows` and `quota_contas`
4. For each row (already without `without_local_codex`):
   - Extracts `base`, `account` (if `-`), `unit`
   - Per-account provider (`prefix` in `accounts` or `AUTO_ACCOUNT_PROVIDERS`):
     - Limit = registration or collector default; unit = registration
     - Account outside the registry and not auto → ignored
   - Per-account provider without suffix → ignored (the total does not alert)
   - Window in `quota_alert_windows["por_provedor"][base]` or `padrao`
   - `lim > 0` and `< NO_CEILING` and `used` not null → `pct`
   - Severity by `thresholds.quota`
   - `Finding` kind `cota.agente`, fp `cota.agente:<provider>:<window>`

## `quota_overview` (RAG / Hoje (Today) panel)

`derive.quota_overview(conn, states, th)`:
- `th.quota.enabled == False` → `desligado`
- Collector gap → `unknown` + reason
- Same query (without `1m`/`30m`, without `without_local_codex` — already in the collector)
- Filters `lim > 0`, `used` not null
- Worst `MAX(pct)`
- `sig(level, {provider, window, pct}, reason)`

## Hil's configuration (UI Configuração → Quotas)

| Field | Where | Effect |
|---|---|---|
| `thresholds.quota.warn_pct` | `alert_settings` | Yellow (default 70) |
| `thresholds.quota.danger_pct` | `alert_settings` | Red (default 90) |
| `thresholds.quota.enabled` | `alert_settings` | Turns on/off |
| `quota_alert_windows.padrao` | `alert_settings` | Default windows |
| `quota_alert_windows.por_provedor.<slug>` | `alert_settings` | Overrides per provider |
| `quota_contas.provedores.<prov>.unidade` | `alert_settings` | Unit (today `requests`) |
| `quota_contas.provedores.<prov>.contas[]` | `alert_settings` | List of `nome`, `limite` |

## `agent-control.sh` default limits (`/opt/data/MALICE/agent-control/limits.conf`)

> Update: `agent-control.sh limits <agente> <unidade> <periodo> <valor>`

| Agent | Unit | Period | Limit | Reset |
|---|---|---|---|---|
| codex | tokens | monthly | 1M | monthly |
| codex | requests | monthly | 1K | monthly |
| claude | tokens | weekly | 500K | weekly |
| claude | requests | weekly | 1K | weekly |
| opencode | tokens | weekly | 999M | weekly |
| opencode | requests | weekly | 999M | weekly |
| gemini | tokens | daily | 1.5M | daily |
| gemini | requests | daily | 50 | daily |
| agy | tokens | weekly | 2M | weekly |
| agy | requests | weekly | 1K | weekly |

## `rate-limiter.sh` default rate limits

| Agent | Unit | 1m | 30m |
|---|---|---|---|
| codex | requests | 5 | 100 |
| codex | tokens | 50K | 500K |
| gemini | requests | 5 | 100 |
| gemini | tokens | 100K | 1M |
| agy | requests | 10 | 200 |
| agy | tokens | 100K | 1M |
| claude | requests | 10 | 200 |
| claude | tokens | 50K | 500K |
| opencode | requests | 999K | 999K |

## Quick check on the host

```bash
/opt/data/MALICE/scripts/agent-control.sh status
/opt/data/MALICE/scripts/rate-limiter.sh status
sqlite3 /opt/data/z-cockpit/cockpit.db "
  SELECT provider, window, used, lim, ts FROM quotas
  WHERE window IN ('daily','weekly','monthly')
  ORDER BY provider, window, ts DESC LIMIT 50;
"
sqlite3 /opt/data/z-cockpit/cockpit.db "
  SELECT key, value FROM alert_settings WHERE key LIKE 'quota%';
"
```

## Pending

1. Optional OpenCode daily cap (the user sets it, no default)
2. API for OpenCode account usage/balance — if it exists, it requires a token; **do not use** without Hil
3. Confirm the value of the Go 5h window in the console before alerting on $
4. Extend `AUTO_ACCOUNT_PROVIDERS` (today only `openrouter`)
5. Grok `team/no_billing` — decide whether "sem cota" (no quota) appears in the panel

## References

- Code: `server/collectors/quotas.py`, `server/alert_detectors.py::detect_quota`, `server/derive.py::quota_overview`, `server/codex_quota.py`, `server/collectors/ninerouter.py`
- Scripts: `deploy/bin/agent-control.sh`, `deploy/bin/rate-limiter.sh`, `deploy/bin/opencode-usage.py`, `deploy/bin/ninerouter-usage-export.py`
- Zk: `cockpit.opencode-quotas`, `cockpit.agendamento.motor-alertas#quota-disk-and-deploys`, `cockpit.seguranca.rotinas-alertas#gaps-closed-on-2026-12-06-so_avisar-examples-quota-disk-deploys`
- Tests: `tests/blue/test_opencode_usage_blue.py`, `tests/blue/test_alerts_blue.py::test_quota_long_windows_only_by_default`, `tests/blue/test_alerts_blue.py::test_openrouter_per_account_daily`
