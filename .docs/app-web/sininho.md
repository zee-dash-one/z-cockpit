---
id: cockpit.web.sininho
title: "Web app: top bar alert bell"
summary: "Header #bell: count, color, panel, own refresh (60 s), network failure and accessibility. Read when touching lib/bell.js or the header."
kind: reference
tags: [web, app, sininho, alertas]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: top bar alert bell

## Context

Global header item (`#bell`, `lib/bell.js`, mounted in `app.js`): read only of `GET alerts?state=vivos&limit=100`, count of open critical alerts and warnings, panel with up to 8 alerts and its own scheduler (`REFRESH.bellMs`). Read when changing the bell. Acknowledge and dismiss actions are in [notificacoes.md](notificacoes.md).

## Top bar alert bell

- **Where:** `#bell` in the header, before user/logout (`lib/bell.js`, mounted in `app.js`). Read only: makes a single `GET alerts?state=vivos&limit=100` (open + acknowledged; dismissed ones do not come). No write route; acknowledging and dismissing stay in `#/notificacoes` (local session of hil), and the panel says so in one line when there is an open alert.
- **Count and color:** counts only an `aberto` alert, not dismissed, with severity `critico` or `aviso` (`info` and `reconhecido` do not count). Color by the worst open severity (critical = failure, warning = attention); without alerts, neutral bell without a number; above 9 shows "9+". Computed on the client from the list (the API only brings `live_counts` aggregated by state and severity, without separating dismissed ones).
- **Panel (popover):** count by severity and up to 8 alerts (critical first, then the most recent `last_at`; includes acknowledged), each with severity icon/color (`status-ui.js`), title, short summary, "há X min" (X min ago) and state. Each item leads to `#/notificacoes?alerta=<id>` (the screen opens that alert); **Ver todas** (View all) leads to `#/notificacoes`. Both close the panel. Empty: "Nenhum alerta aberto" (No open alert).
- **Updating:** the screen scheduler is per screen and does not serve a global item; the bell has its own: `REFRESH.bellMs` (60 s), plus one read on opening the panel and when the tab becomes visible again; pauses with the tab hidden; one request at a time. A network failure does not erase the last good state: the panel shows "Desatualizado há X" (stale for X) and the bell gets "(desatualizado)" (stale) in its label. Without any good state: neutral bell with `title` "indisponível" (unavailable) and never a number.
- **Accessibility:** `button` with `aria-label` ("Notificações: 2 alertas abertos, crítico"), `aria-expanded`, `aria-controls`; on open, focus goes to the panel; Esc closes and returns focus to the button; clicking outside closes; Tab goes through the links; the animation only runs without `prefers-reduced-motion`. API text enters only through `h()` (text).
