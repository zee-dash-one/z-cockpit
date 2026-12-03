---
id: cockpit.web.libs
title: "Web app: lib/* libraries and live updating"
summary: "Role of each file in web/app/lib (refresh, dom, router, errors, ui, forms, crud, pulse...) and the live update scheduler. Read when touching lib/* or the refresh rate of the screens."
kind: reference
tags: [web, app, lib, refresh]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: lib/* libraries and live updating

## Context

Map of `web/app/lib/`: each module and what it does, plus the live update scheduler (`lib/refresh.js`, numbers in `lib/config.js`). Read when creating or changing a library, when changing a screen's interval or when debugging background requests. The shell is in [casca.md](casca.md).

## Files in lib/

| File | Role |
| --- | --- |
| `lib/refs.js` | single source of the name and link of a task (`projeto#código`), document and PRD; `linkifyRefs(texto)` turns into links the references and the cockpit links the agent writes (DOM nodes, never innerHTML). The server side is `server/taskref.py` (same hash, checked in `refs.test.js`). Whatever shows a task, run or report imports from here; do not build `projeto/código` by hand |
| `lib/refresh.js` | central scheduler (pure: clock, `document` and `navigator` come in through `env`; tested with a fake clock) |
| `lib/config.js` | the only place with the update numbers (floor, 5 s, 30 s, backoff, jitter) |
| `lib/net.js` | passes the load's `AbortSignal` to the reads (GET only) |
| `lib/focus.js` | returns focus to the same element after redrawing |
| `lib/dom.js` | `h(tag, attrs, ...filhos)`: API text enters only as a text node or attribute value; no `innerHTML`; removes ANSI and control characters (NUL) |
| `lib/format.js` | age, size, date, RAG for chip/meter (pure) |
| `lib/router.js` | `parseHash`, `sameRoute` (pure; the Infra tab counts as another page) |
| `lib/errors.js` | `errorMessage`, `loadAll` (one block failing does not bring down the screen), `fingerprint` |
| `lib/orbit-map.js` | API to z-orbit JSON (pure, never makes up data) |
| `lib/ui.js` | zui markup builders (panel, alert, meter, table, dialog); `chip` survives only in the "atualizado" (updated) badge at the top (`app.js`) |
| `lib/menu-dismiss.js` | closes the menu tree (`details.app-menu` and panels elsewhere in the DOM) on outside click, one-click menu switch, Escape at the active level and clears listeners on unmount; tested in `test/menu-dismiss.test.js` |
| `lib/bell.js` | top bar alert bell (`createBell`, `summarize`): read only, tested in `test/bell.test.js` |
| `lib/status-ui.js` | single state builder: icon + color (`data-kind`) + time (`status`), block counter (`countBadge`), flow state (`flowState`); tested in `test/status-ui.test.js` |
| `lib/smart-search.js` | generic smart search: accent-free normalization, aliases, 1 typo, highlight, `/` shortcut, `searchBox`, `makeViewStore` (remembered filters) |
| `lib/sections.js` | per-screen tabs (`SECTIONS`, `sectionFor`): second segment of the hash |
| `lib/portfolio-view.js` | sorting, counters and search terms of Portfolio (rule of 3 active) |
| `lib/agents-view.js` | cards, alerts, last run and search terms of the **Agentes** (Agents) screen |
| `lib/forms.js` | validators that mirror the Pydantic models (`extra="forbid"`), body assembly (only model fields; PATCH only what changed) and mapping of 422 errors to fields (pure, tested) |
| `lib/crud.js` | field-guided form (in the document editor window), single-use secret dialog, filters and project selector |
| `lib/doc-shell.js`, `lib/doc-window.js`, `lib/doc-editor.js`, `lib/rich-editor.js`, `lib/rich-md.js`, `lib/md-edit-ops.js` | document editor: layout, window, **Markdown**/**Prévia** (Preview) tabs, conversion between Markdown and rendered text; see [editor-documento.md](editor-documento.md) |
| `lib/kn-data.js`, `lib/kn-ui.js`, `lib/md.js` | **Conhecimento** (Knowledge) screen: pure helpers (tokens, tree, links, per-section load), DOM builders and safe Markdown; see [conhecimento.md](conhecimento.md) |
| `lib/tablestate.js` | preserves search, sorting, page size and page of the tables across updates |
| `lib/pulse.js` / `lib/pulse-ui.js` | InfraPulse: state -> badge and tone (invariant: never green without `state=ok`), worst level, row links, quota grouping; the card reused by **Hoje** (Today) and Infra & Quotas |
| `lib/raw.js` | raw POST, only to read the `confirm_token` from the 428 of approve |
| `lib/run-report-ui.js` | run report in fixed sections, reference links and `report.actions` rendered by `delivery-actions-ui.js` |
| `lib/delivery-actions-ui.js` | fixed actions from the report (**Publicar front** (Publish front end), **Instalar código e reiniciar** (Install code and restart), **Reiniciar Cockpit** (Restart Cockpit)): target, commit, effect, job state, duplicate blocking and a single click that creates, approves with `confirm_token` and follows the job; tested in `test/delivery-actions.test.js` |

## Live updating

One scheduler per screen (`lib/refresh.js`), created after the first load and destroyed on route change.

- **"Sonda" (Probe) card on the Infra dashboard** (`#/infra`): native `<details>/<summary>`, closed it shows the summary ("6 alvos · todos ok" (6 targets · all ok), "2 em alerta" (2 in alert), "Nenhuma sonda cadastrada" (No probe registered)); open, a 2-column grid (1 column below 520 px; registration order, severity shows in the dot and in the **Em alerta** (In alert) strip) with one item per target from `GET /api/network` (`targets`), name and dot only, with space between the summary bar and the list; the focus ring stays inside the item (negative `outline-offset`), without covering the border. Green only with `state ok` and `level green`; warning and danger follow the server `level` (no new threshold); disabled, stale without level, no data: gray. The dot has `role=img`, `aria-label` and `title` with the state in words ("ok · 14 ms") and the shape changes by tone (● ▲ ■ ○), so it does not depend on color alone. Each item leads to `#/infra/rede`. Pure logic in `lib/infra-dash.js` (`probeTarget`, `probeCard`, tested). The open/closed state is kept in a module variable and in `sessionStorage` (`cockpit.infra.sonda.open`), so the 5 s redraw does not close the card. Targets in alert keep appearing in the **Em alerta** strip through the `rede` item (not duplicated). The dashboard already fetched `network`.
- **Interval per screen**, declared in the view itself: `export const refresh = { intervalMs: REFRESH.fastMs }`. Today, Infra and Agents: 5 s. Portfolio, Knowledge, Settings and the **Gerir** (Manage) screens: 30 s. The numbers live only in `lib/config.js` (`floorMs` 2 s: nothing runs below that; `fastMs`, `slowMs`, `backoffMs`, `jitter`). To change the rate of one screen, change the constant in the view; to change all of them, `config.js`.
- **Only with the screen showing:** tab visible AND route active AND `navigator.onLine`. Otherwise there is no request or timer. On return (`visibilitychange`, `online`, `pageshow`, route change) it fetches right away if the data is older than the interval; otherwise it waits only for what is left. No accumulated burst.
- **No overlap:** chained `setTimeout`, one fetch at a time; the `AbortController` cancels the fetch on hiding or changing route (reads receive the signal through `lib/net.js`) and the late response is discarded.
- **Error:** backoff 5, 10, 20, 40, 60 s (cap 60 s, ±10% jitter; never below the screen interval), back to normal on the first success. Whole screen without response: **Sem conexão com o servidor** (No connection to the server) strip, the last good data stays and the screen darkens (never green). A block that fails keeps the last good data and the strip names the block; the other blocks update.
- **Do not destroy what the user is doing:** the cycle is skipped (and tried on the next one) with a `z-dialog` open, a field in focus, text selected or a button busy. If the user becomes busy during the fetch, the result is discarded. After a write (`ctx.reload()`) it fetches right away, ignoring "busy".
- **Updates in place:** only redraws if the data changed (compares without `sampled_at`/ages); preserves scroll, focus, search/sorting/page/size of the tables and the orbit selection. Age badges keep counting between fetches; those that show the age of the response itself go back to "agora" (now) on each good fetch.
- **Header:** "ao vivo · atualizado há Ns" (live · updated N s ago; green only if the last cycle succeeded and is recent), "pausado (aba oculta | sem rede)" (paused (tab hidden | no network)), "sem conexão com o servidor, tentando de novo em N s" (no connection to the server, retrying in N s). Text only, no animation.
- **Tests:** `web/app/test/refresh.test.js` (fake clock: cadence, hidden tab, return, route, overlap, backoff, busy, floor, per-screen interval, `destroy`).

**Known limit:** the 5 s front end interval only helps if the server measures at the same frequency. The `infra` collector runs every 60 s (1 min timer), so CPU and memory change only about once a minute on the server; between measurements the front end reads the same number. Touching the collector or the timer is backend work and depends on a decision by Hil.
