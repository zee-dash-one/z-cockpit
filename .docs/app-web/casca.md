---
id: cockpit.web.casca
title: "Web app: shell, routes and limits"
summary: "Front end shell (index.html, app.js, views), hash route table, common behavior and known limits. Read when touching the router, adding a route or checking what does not exist yet."
kind: reference
tags: [web, app, rotas, casca]
parent: cockpit.web
status: stable
updated: 2026-12-29
---

# Web app: shell, routes and limits

## Context

Web app shell in `web/app/`: `index.html`, `app.css`, `app.js` (hash router and view loading), one view per screen and the known limits. Read when creating or changing a route, when touching routing or before claiming that something is "missing" in the front end. `lib/*` libraries in [libs.md](libs.md); route by route with endpoints in [endpoints.md](endpoints.md).

## Shell structure

| File | Role |
| --- | --- |
| `index.html` | shell: sidebar with the screens (links work without JS), top bar with session, `<main>`, notices (`#toasts`) and tracking stack (`#watch`) |
| `app.css` | only what belongs to the app (layout, composition), with `--z-*` tokens |
| `app.js` | hash router, on-demand view loading, errors, starts the update scheduler |
| `views/*.js` | one view per screen: `{ title, load(route), render(data, route, ctx) }` |
| `test/` | `node --test` (no dependency) |

## Routes

`#/hoje` (default), `#/portfolio`, `#/portfolio/<slug>[/<aba>]` (tabs `tarefas`, `saude`, `bancos`, `memoria`, `prds`), `#/agentes[/<aba>]` (`fila`, `execucoes`, `propostas`, `acessos`; `#/agentes/agente/<agente>` is the detail), `#/infra[/<aba>]`, `#/conhecimento[/<id>]` (documentation node; `?secao=`, `?projeto=`, `?inteiro=1`, `?caminho=`; tabs `incidentes`, `eventos`; see [conhecimento.md](conhecimento.md)), `#/config` and, in the **Gerir** (Manage) group, `#/tarefas`, `#/memoria[/<slug>]`, `#/prds[/<slug>]`, `#/bancos`, `#/acessos`, `#/rotinas` (list), `#/rotinas/pipe` (pipeline overview) and `#/rotinas/<id>` (the routine) and `#/notificacoes[/<aba>]` (tabs `canais`, `regras`, `catalogo`; `?alerta=<id>` from the message link opens the alert). Each tab is its own page that fetches only what it draws; an invalid tab goes back to the screen's dashboard; an invalid slug is discarded; an unknown screen goes back to **Hoje** (Today). The interface standard is in [principios-ui.md](../principios-ui.md).

## Behavior

- Reads are open; writes use `cockpit-api.js` (401 leads to login with `?next=`; 403/409/422 become a `z-alert` or a notice with the server message).
- Live updating: see [libs.md](libs.md#live-updating). The orbit is reused and only receives `update()` when the JSON actually changed; the focus selection is kept.
- Each block carries a status indication (icon + color + time, `lib/status-ui.js`); per row only when the times diverge. `stale` blocks appear as **desatualizado** (stale). No category chips; see [principios-ui.md](../principios-ui.md).
- API down: **Hoje** tries `/cockpit/snapshot.json` (written by `z-cockpit-collect.timer`); if the file exists, it shows the data with a notice and the badge with the real age of the snapshot. Without a snapshot, the error appears as before; nothing is made up (`lib/snapshot.js`).
- Quota threshold bands come from `settings/thresholds`.

## Known limits

- CPU, memory and disk have no threshold band in `settings/thresholds`: the meters show the value without a color verdict (z-orbit applies its own 60%/90% rule).
- Network and internet do not appear in the outer ring of the orbit (the orbit shows only CPU, memory and disks); network appears in the **Infraestrutura** (Infrastructure) card.
- The `rede` (network) collector measures every 60 s: latency and target state change only once a minute, even with the screen updating every 5 s.
- Registration of https links (certificates) has no HTTP route; certificates stay "não se aplica" (not applicable) until someone uses the CLI.
- Table search, sorting, page size and page are preserved across updates (reapplied by the zui controls).
- zui puts `white-space: nowrap` on cells; `app.css` allows line wrapping.
- Approve/reject, editing the next action and resolving an incident were verified only up to the redirect to login (without a session); the logged-in flow depends on Hil.
- Rejected proposed tasks become `descartada` through `PATCH`; there is no dedicated rejection route.
- Mobile: it only avoids breaking (the sidebar becomes a bar; the orbit stacks).
