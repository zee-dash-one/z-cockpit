---
id: cockpit.design.principios
title: "Cockpit interface principles (v2)"
summary: "Front-end norm: ten UI principles, complementary rules, status component contract and chip inventory. Read before creating or reviewing any screen; it overrides older documents."
kind: decision
tags: [design, ui, principios, status, chips]
parent: cockpit.design
status: stable
updated: 2026-12-29
---

# Cockpit interface principles (v2)

## Context

Front-end norm (`web/app`) for **every new or reviewed screen**, consolidated on 2026-12-04: ten principles (simple dashboard first, tabs as pages, few chips, native `Meter`, mirrored series, search, updating only with the screen visible, accessibility, card grid), complementary rules, the status component contract and what replaces each chip. If something here conflicts with an older document, this one wins. Origin and links in [Origin and status](#origin-and-status).

## Origin and status

Front-end norm (`web/app`). Extracted from what is already built in **Infra & Quotas** (`views/infra.js`, `lib/quota-ui.js`, `lib/quota-view.js`, `lib/quota-search.js`, `lib/infra-dash.js`, `lib/refresh.js`) and from the decisions recorded in [app-web.md](app-web.md) and [padroes-graficos.md](padroes-graficos.md). It applies to **every new or reviewed screen**.

Status: **decision** (consolidated on 2026-12-04 from Hil's request). If something here conflicts with an older document, this one wins.

## The ten principles

### 1. Simple dashboard first

The entry page of each area shows **only numbers and what is in alert**.

- "Em alerta" (In alert) band at the top: only items with failure, stale, without data or in warning/danger; each item is a link to where it gets resolved. Nothing in alert and recent data: one line "Tudo em ordem" (All in order; green only in this condition).
- Number cards, each a link to the subject's page. Without data or stale: the card says "sem dado" (no data), **never green**.
- Reference: `dashboard()` in `views/infra.js`, `dashboardAlerts`/`dashboardCards` in `lib/infra-dash.js`.

### 2. Tabs are separate pages

Each tab is its own route (`#/<tela>/<aba>`), which **fetches only what it draws**. Switching tabs reloads the page (the scheduler restarts) and focus goes to the title. An invalid tab goes back to the screen's dashboard. No "everything on one screen" with infinite scrolling.

- Reference: `#/infra/<aba>`, `tabBar()` in `views/infra.js`, `route.section` in `lib/router.js`.

### 3. Hierarchy by clicks

The most important is visible without clicking; the less important requires more clicks.

| Level | Where | What it shows |
| --- | --- | --- |
| 0 | screen dashboard | numbers and alerts |
| 1 | tab | list in cards or table, with the essentials per item |
| 2 | detail (`#/<tela>/<aba>/<item>` or `#/<tela>/<item>`) | everything about the item, bar meters, history |

The detail has a **"Voltar para ..."** (Back to ...) button in place of the search (a real link, not `history.back()`), focus on the title on open, an invalid item goes back to the list. Reference: `quotaDetail()` in `lib/quota-ui.js`.

### 4. Few chips; single status with icon + color + time

- **At most 1 to 2 chips per block**, and only when they combine **data + icon + color** (e.g. counter "3" in the header of "Aprovações pendentes" (Pending approvals)). Category (type, scope, slug, stage) is **plain text** or a column, not a chip.
- **"Em dia" (up to date) and "ok" are the same state**: a single element, check icon + time ("✓ há 2 min", 2 min ago), **without chip**.
- **Failure**: × icon + danger color + time. **Stale**: △ icon + warn color + time. **No data**: neutral ○ icon + "sem dado".
- **Do not repeat the age badge on each row**: one indication per block when all rows share the time; per row only when they differ (`sharedTs` in `lib/quota-view.js`).
- Inherited invariant (tested in `lib/pulse.js`): **never green without `state=ok`**. Stale, failure and no data never become a check.
- Single implementation: `lib/status-ui.js`. No screen builds a state chip by hand.

### 5. Meters: native Meter for the ~3 most important, the rest in numbers

- On the card: up to **3** `<meter class="z-progress">` (colored by the browser according to `low`/`high`/`optimum`; no segmented bar), chosen by highest usage/risk. The rest becomes a compact number without a bar.
- The **resource meter `z-meter` (segmented bar)** appears only on the detail page.
- **Warning/danger bands come from the user's configuration** (`GET /api/settings/thresholds`), **never fixed in code**. Without a configured band: neutral `<progress>`, no color verdict.
- Reference: `nativeMeter()`/`topMeters()` in `lib/quota-ui.js`/`lib/quota-view.js`.

### 6. Time series in the mirrored pattern

Every time chart follows [padroes-graficos.md](padroes-graficos.md) (inbound above, outbound below, a gap breaks the line, cap 1/2/5, accessible text). Shared geometry: `lib/traffic.js` (SVG) and `lib/turbo.js` (canvas).

### 7. Smart search

Lists with more than ~8 items have a search field:

- lowercase without accents, substring, **aliases** (agent/provider, state, window), 1 typo in terms of 4+ letters;
- shortcut **`/`** focuses, **Esc** clears; counter "N de M" (N of M); empty state with a "Limpar filtros" (Clear filters) button; highlight with `<mark>` only in text nodes;
- state (search, filters, order) in **`sessionStorage`**, reread on each draw; filtering **redraws in place**, without depending on a new API fetch.
- Generic implementation: `lib/smart-search.js`, extracted from `lib/quota-search.js`.

### 8. Live updating only with the screen visible

Scheduler `lib/refresh.js`: visible tab **and** active route **and** online; one fetch at a time; backoff on error; does not redraw with a dialog open, a field focused or a selection; redraws only if the data changed. Interval declared in the view (`export const refresh = { intervalMs: REFRESH.fastMs | REFRESH.slowMs }`); numbers only in `lib/config.js`.

### 9. Accessibility

- An icon is never alone: `role="img"` + `aria-label`/`title` with the state in words; the shape changes by tone (✓ △ × ○), so color is not the only clue.
- Visible focus; focus on the title when changing route/tab/detail; focus returned to the button that opened a dialog.
- API text only as a text node (`h()` in `lib/dom.js`); no `innerHTML`.

### 10. Cards in a responsive grid

Comparable items (agents, active projects, services) in cards on an `auto-fill` grid (`minmax(280px, 1fr)`), 1 column on mobile. A table only for long, homogeneous lists (tasks, executions, databases).

## Complementary rules (decided in this plan)

- **Actions**: at most 1 visible primary action per item (button); the others in a "Mais" (More) menu (native `<details>`). An action that **executes** something (job) always goes through confirmation and through Hil's approval.
- **Writing**: without a session, writing leads to login (`cockpit-api.js`); 403/409/422 become a `z-alert` with the server's message.
- **Parity**: what applies on desktop applies on mobile (no hiding a function; only reorganize).
- **Band numbers**: any number that decides color belongs to the user (`settings/thresholds`). If the key does not exist, the item shows the value without color and the plan records the missing key.

## Status component (contract)

`lib/status-ui.js` exports:

```js
// normalized state: "ok" | "warn" | "fail" | "stale" | "unknown" | "na"
statusOf({ state, level })            // pure: observation state + health level -> a single state
status({ kind, at, ageS, label, live, words })  // element: icon + (color via data-kind) + text "há 2 min"
countBadge(n, tone)                   // the only "chip" allowed: counter in the block header
```

`statusOf` rules (they mirror `pulseBadges` from `lib/pulse.js`):

| Observation `state` | `level` | result |
| --- | --- | --- |
| `ok` | `green` or absent | `ok` (✓) |
| `ok` | `yellow` | `warn` (△) |
| `ok` | `red` | `fail` (×) |
| `stale` | any | `stale` (△, "desatualizado") |
| `failed` | any | `fail` (×, "falha") |
| `unknown` / absent | any | `unknown` (○, "sem dado") |
| `na` | any | `na` (text "não se aplica" (not applicable), no color icon) |

The element keeps the attributes `data-age-s`, `data-rendered`, `data-age-prefix`, `data-age-label` (and `data-age-live` when it is the age of the response itself) and ends with **a text node**: the clock in `app.js` rewrites `el.lastChild.data` between fetches.

## What replaces each chip

| Category | Use |
| --- | --- |
| Age / freshness | `status()` once per block; per row only if it differs |
| State + level | one `status(statusOf(...))` element, never two chips |
| RAG health | `status()` with the level's `kind`; axis detail only in the Health tab |
| Flow state (job, run, task, PRD) | text + small state icon (`flowState()` in `status-ui.js`); only `requested` and `failed` with color |
| Category (type, scope, slug, stage, environment) | plain text or a column |
| Counter in the header | `countBadge()`; zero = no badge |
| Summary | number cards on the dashboard (principle 1) |
| Action feedback ("salvo" (saved)) | status text (`role=status`) that disappears, or toast |
| Database flags | one warning icon + text in the "Observação" (Note) column |

The badge of the Turbo modal ("ao vivo" (live), `lib/turbo*.js`) already follows the pattern.

## Decisions behind the standard

- **One status component** (`lib/status-ui.js`) instead of a chip per state and per age: a single place decides icon, color and time.
- **Tabs and details are routes** (`#/infra/<aba>/<item>`), so each one can be opened and shared directly.
- **Cards per agent that executes** on the Agents screen; identities with a token stay on the Access tab.
- **Assigning is not executing:** `assigned_to` is only data. Dispatch creates a job that still needs approval, and only `hil` can request it.
- **Action menu in a native `<details>`:** accessible and without a dependency.
