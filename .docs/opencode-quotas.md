---
id: cockpit.opencode-quotas
title: "OpenCode: quotas of the free models and the Go plan"
summary: "OpenCode Zen and Go plan limits: what is verified, what is unconfirmed, how the cockpit measures, open decisions. Read when touching the OpenCode collector or quota bands."
kind: reference
tags: [opencode, quotas, pesquisa, agentes]
parent: cockpit
status: stable
updated: 2026-12-29
---

# OpenCode: quotas of the free models (Zen) and the Go plan

## Context

What OpenCode publishes about its limits and what the cockpit can measure on its own. Sources accessed on 2026-12-04; third-party ones are marked as such.

**TL;DR:** Zen publishes no limit for the free ones; Go has 5 h (20%), weekly (50%) and monthly windows. The cockpit only measures usage from the local database. See [verified](#verified), [unconfirmed](#unconfirmed), [how it measures](#how-the-cockpit-measures) and [open decisions](#open-decisions-for-hil).

## Verified

1. **Free Zen models (list on the documentation pricing page).** Source: <https://opencode.ai/docs/zen> (accessed 2026-12-04, via automated reading). Listed as "Free": `big-pickle`, `tinsel-alpha-free`, `tidepool-alpha-free`, `seaglass-alpha-free`, `iceman-free`, `deepseek-v4.1-flash-free`, `flint-40b-free`, `hy4-flash-free`, `mimo-v2.6-flash-free`, `nemotron-3.5-lightning-free`, `nemotron-3.5-super-vl-free`, `subq-savant-1.4-free`. `jev-1.13-free` appears as free, but it is a decision model, not a chat one. Recognition: most end in `-free`, but `big-pickle` does not. The list changes over time; the source is the page, not an endpoint.
2. **Zen publishes no limit for the free ones.** Same source (accessed 2026-12-04): there is no limit per minute, day, month, tokens or requests. The only exception: SubQ Savant 1.4 Free has "its own daily request limit", with no value.
3. **Client restriction.** Same source (2026-12-04): "Free-tier chat models require OpenCode". The free chat ones only accept requests from OpenCode itself. Implication for the cockpit: it can only **measure** usage from the local database; it cannot call these models.
4. **Hiding free ones.** Same source: variable `OPENCODE_DISABLE_FREE_MODELS=1` hides the free models.
5. **Go plan: quota.** Source: <https://opencode.ai/docs/go.md> (accessed 2026-12-04). Text: "The 5-hour limit is 20% of your monthly allowance."; "The weekly limit is 50% of your monthly allowance. It resets on Monday at 00:00 UTC."; "Your monthly allowance resets when a new paid period starts."; price "$10/month". Monthly limits in dollars appear per model (e.g. decision, "$10 on Go and $40 on Go Plus"). **There is no dollar value per 5 h window nor a total quota on the page.**
6. **Go has no `-free` models** on the page (accessed 2026-12-04). The models are paid within the quota. There is the mention that, on reaching the limit, "you can continue using the free models", without naming them.
7. **429 error of the free limit.** Source: <https://manifest.build/errors/opencode-zen/429-freeusagelimiterror-60fcef/> (third party; page "Last verified Aug 18, 2026"; accessed 2026-12-04). Type `FreeUsageLimitError`, HTTP 429, message "Rate limit exceeded. Please try again later.". No `retry-after` in the example; no reset window; body with `"metadata": {}`. It says the gateway passes on the upstream provider's limit, regardless of balance.
8. **Official report of blocking.** Source: <https://github.com/anomalyco/opencode/issues/42074> (issue opened on 2026-08-12; accessed 2026-12-04). Report of 429 `FreeUsageLimitError` on `deepseek-v4-flash-free` by direct API call. No maintainer reply; closed as duplicate by the author. No blocking window or `retry-after` cited. One user attributed the problem to the `User-Agent` header (opinion not verified in the code). The author said, on 08-15, that the 429s became "much less noticeable".

## Unconfirmed

- **"100 requests/day" on free Zen** (opencode.asia): third-party source, unconfirmed. Do not use.
- **Duration of the free 429 blocking window** (hours, day, reset): not published. The 17 h report is isolated.
- **Dollar value of Go's 5 h window**: the search indicated "$12 of usage / 5 h, $30 weekly, $60 monthly" (source: search snippet, not an official page). It **conflicts** with the `go.md` page, which gives no dollar value for the window. Do not use until confirmed.
- **`retry-after` in the 429**: there is no official evidence.
- **`/models` endpoint as the official list of free ones**: not verified.
- **Recent deprecation changes of the free ones**: there is no official date; the pricing page list is the only reference, with no history.
- **Region**: `tinsel-alpha-free` only in some regions (source: zen docs; no detail).

## How the cockpit measures

- **Source**: `~/.local/share/opencode/opencode.db` (v2.4.3), read by `deploy/bin/opencode-usage.py` as `melchior`, inside the host snapshot (`host-snapshot.sh`, with explicit `OPENCODE_DB`), never by `zcockpit`, which has no ACL on the database. Opens with `mode=ro`, `query_only=ON`, refuses symlinks. Never reads `account` or `credential`.
- **Fixed query** (constant `QUERY`) only on `session_message` (`type='assistant'`), columns via `json_extract`: `time_created`, `model.providerID`, `model.id`, `tokens.input/output/reasoning`, `cost`, `error.type`, `error.retryAfterMs`. No content, title, directory or session ids.
- **Output**: `/opt/data/z-cockpit/host/opencode-usage.json` (`v: 1`), local windows `daily` (00:00), `weekly` (Monday 00:00) and `monthly` (day 1), each with requests, tokens (input; output = output + reasoning), free x paid, `free_limit_hits` (`provider.free-limit`), `last_free_limit_at`, `retry_after_ms_max`, `cost_usd` and `top_models` (up to 5; an id outside `^[A-Za-z0-9._:/-]{1,80}$` becomes `outro`). Free = provider `opencode`/`opencode-go` and id ending in `-free` (`big-pickle` is not counted as free). On error, the script exits != 0 with no stdout and the previous snapshot ages.
- **Rows in the collector** (`quotas.py`, source `opencode-usage`): `opencode:requests` and `opencode:tokens` in `daily|weekly|monthly`, `opencode:free_hits` in `daily`, all with `lim = 999999999` ("sem teto", no cap). Once read successfully, it discards the `opencode:*` rows from `agent-control`; if it fails, it keeps those. JSON outside the strict format becomes `BadFormat`.
- **Threshold band**: no published cap, hence no color by percentage. A user-configurable cap is left open (below).

**Implication of the restriction (item 3):** the cockpit measures from the local database; it does not call free models or try to reproduce requests.

## Open decisions for Hil

1. **Optional daily cap for OpenCode**, as a user-defined threshold band (e.g. requests/day). No default value in the code, since there is no published limit.
2. **Usage/balance API per account in the console**: not found in the documentation consulted. If it exists, it would require storing a token in the cockpit; **do not use** without a decision by Hil. Nothing was tested.
3. **Confirm the value of Go's 5 h window** in the console before any alert based on dollars.
