---
id: cockpit.claude-quotas
title: "Claude Code: source of the subscription quotas"
summary: "Why the cockpit reads the Claude subscription windows with get_usage, which other surfaces exist and their limits, how windows renew and what never leaves the official client."
kind: reference
tags: [claude, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Claude Code: source of the subscription quotas

## Context

The cockpit shows the same 5-hour and weekly windows as Usage, read with the [`get_usage`](claude-quotas/get-usage.md) request of the official client: percentage and renewal per window, without inference and without cost. The request is experimental: it proves neither stability, permitted frequency nor parity with the web panel. Local transcripts give a separate number, the [telemetry](conhecimento/cotas-calculo.md) of tokens and requests, with operational caps.

## Surfaces compared

| Surface | What it provides | Limit for the cockpit |
| --- | --- | --- |
| `get_usage` control request | percentage and renewal of `five_hour` and `seven_day`, structured | experimental in the SDK; **in use** |
| `/usage` in print mode | the same percentages, as text inside `result` | no public schema for the lines; the text changes between versions. [Commands](https://code.claude.com/docs/en/commands) · [CLI reference](https://code.claude.com/docs/en/cli-reference) |
| JSON on stdin of `statusLine` | `rate_limits.five_hour` and `.seven_day` with `used_percentage` and `resets_at` | depends on the first response of an interactive session; the runner uses `claude -p`. [Status line](https://code.claude.com/docs/en/statusline) |
| `rate_limit_event` of the Agent SDK | limit event tied to a session | no guaranteed pair of windows nor a standalone read. [SDK reference](https://code.claude.com/docs/en/agent-sdk/typescript#sdkratelimitevent) |
| Analytics Admin APIs | organization usage and cost | exclude subscriptions authenticated on claude.ai. [Claude Code Analytics](https://platform.claude.com/docs/en/manage-claude/claude-code-analytics-api) |

## Windows and refresh

- The session window starts on the first message and renews five hours later. The weekly window has a day and time set for the account. Consumption is shared among Claude surfaces. [Windows and renewal](https://support.claude.com/en/articles/11647753-how-do-usage-and-length-limits-work)
- The client may reuse a reading made in the last minute on the same machine and backs off after a limit or a rejected login. [Changelog](https://code.claude.com/docs/en/changelog)
- There is no published limit for automated reads. Weekly bars of specific models are not collected.
- To compare with the panel, use the same account, close instants and the same time zone, window by window.

## Decision

- Use `get_usage`. Validate the format on every read and show unavailability when it diverges. An inactive window may come with a null renewal: that is not unavailability.
- Extract only percentage, renewal per window and instant of observation. Credentials, cookies, session ids, paths and the raw body stay out of the cockpit.
- Authentication stays in the official client. The OAuth Usage route cited in public reports is outside the integration contract. [Authentication policy](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use)
- On failure, keep the last valid reading of each window with its age, and withdraw it once the reset passes.

## Pending

Compare once with Settings → Usage on the web, with the server's account: both windows, percentage and renewal, at the same instant. It requires a browser session of that account.
