---
id: cockpit.claude-quotas.get-usage
title: "Claude Code: get_usage query and collection contract"
summary: "The structured get_usage request, the fields used and discarded, the v2 snapshot contract, cache, frequency, failures and how to install and check the producer on the host."
kind: reference
tags: [claude, quotas, coletores, contrato]
parent: cockpit.claude-quotas
status: stable
updated: 2026-12-29
---

# Claude Code: get_usage query and collection contract

## Context

How the subscription windows leave the official client and reach the screen. The choice of source is in [cockpit.claude-quotas](../claude-quotas.md). Read the [contract](#contract-v2) before touching `deploy/bin/claude-plan.py` or `server/claude_adapter.py`; the [installation](#installing-the-producer) is separate from the application deploy.

## Structured get_usage query

One `control_request` on the `stream-json` input returns one `control_response`, without a model turn and without cost:

```sh
printf '%s\n' '{"type":"control_request","request_id":"u1","request":{"subtype":"get_usage","skip_behaviors":true}}' |
timeout 30s claude -p --input-format stream-json --output-format stream-json --verbose \
  --no-session-persistence --setting-sources '' --settings '{"disableAllHooks":true}' \
  --strict-mcp-config --mcp-config '{"mcpServers":{}}' --tools ''
```

| Item | Observed (Claude Code 2.1.354) or declared in the Agent SDK types |
| --- | --- |
| Windows | `response.response.rate_limits.five_hour` and `.seven_day` (all models), each with `utilization` (0 to 100 or null) and `resets_at` (ISO 8601 or null). An inactive session window comes with `utilization=0` and null `resets_at`. |
| Availability | `rate_limits_available=false` and null `rate_limits` when the plan limit does not apply. `rate_limits` may also come null when the reading is unavailable. |
| Data to discard | everything else: `session`, `behaviors`, credits, spend, `subscription_type`, `limits`, `seven_day_breakdown`, `model_scoped`, `extra_usage`, `meter`. Read only a closed list. `skip_behaviors` avoids scanning the local transcripts. |
| Age of the reading | not stated. Use the local instant of collection; `as_of` inside `seven_day_breakdown` was not validated for this. |

The request is in the published types (`SDKControlGetUsageRequest`, in [sdk.d.ts](https://unpkg.com/@anthropic-ai/claude-agent-sdk/sdk.d.ts)). The SDK method is called `usage_EXPERIMENTAL_MAY_CHANGE_DO_NOT_RELY_ON_THIS_API_YET`: format and name may change in any version.

## Contract v2

- **Source:** the official client, run as `melchior` with the already authenticated session. `deploy/bin/claude-plan.py` neither reads nor exports credentials. The response is reduced in the process; the raw JSON is not written.
- **Snapshot:** `v=2`, `sampled_at` in UTC and `windows`, with `5h` derived from `five_hour` and `weekly` from `seven_day`. Each window has only `utilization` (0–100) and `resets_at` (UTC or null).
- **Adapter:** `server/claude_adapter.py` validates version, keys, types, instant and validity and converts to `QuotaReading` of the provider `claude:plan`. The `quotas` collector writes `used` in hundredths of a percent, `lim=10000` and `reset_at`. A missing, malformed, expired or old window becomes unavailable without invalidating the other.
- **Frequency:** every 15 minutes (`CLAUDE_PLAN_INTERVAL_MINUTES`; an invalid value falls back to 15). It is a cadence chosen here, not an official limit. `.claude-plan-attempt` limits attempts, including failed ones.
- **Age:** a snapshot is valid for up to 20 minutes; future timestamps are rejected. The screen may take one more collector cycle (about 4 minutes) to show it.
- **Failures:** timeout, client error, different envelope, unavailable authentication or no usable window preserve the previous snapshot. The last valid row stays in the database and the reading is reported as unavailable.

## Installing the producer

The application deploy installs `/opt/z-cockpit/app` but **does not update `/opt/z-cockpit/bin`**. After changing the producer or the snapshot script, install them (it changes the host, so it requires Hil's "sim"):

```sh
cd /data/git/z-one/z-cockpit
sudo install -m 755 -o root -g root deploy/bin/claude-plan.py deploy/bin/host-snapshot.sh /opt/z-cockpit/bin/
```

To force the first collection:

```sh
sudo rm -f /opt/data/z-cockpit/host/.claude-plan-attempt
sudo systemctl start z-cockpit-host-snapshot.service
cat /opt/data/z-cockpit/host/claude-plan.json
```

It is complete when the file has `"v": 2` and `claude:plan` shows both windows available in `/api/agents/overview`.
