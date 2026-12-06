---
id: cockpit.web.notificacoes
title: "Web app: Notifications screen"
summary: "Screen #/notificacoes: alerts, channels, rules and catalog; logic in alerts-view, UI in alerts-ui, validation, errors and API gaps. Read when touching alerts or channels in the front end."
kind: reference
tags: [web, app, notificacoes, alertas]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: Notifications screen

## Context

Notifications screen (plan 09, phase 3, second part): four tabs (alerts, channels, rules, catalog) in `views/notificacoes.js`, with `lib/alerts-view.js` and `lib/alerts-ui.js`. Read when changing alerts, channels or rules in the front end. Contract in `server/api_alerts.py`; the top bar bell is in [sininho.md](sininho.md); server rules in [../agendamento/regras-alertas.md](../agendamento/regras-alertas.md).

## Notifications screen

Code: `lib/alerts-view.js` (pure logic: states, filters, local validation, bodies, errors, calls), `lib/alerts-ui.js` (components), `views/notificacoes.js` (the four tabs). Contract: `server/api_alerts.py` and `server/alerts.py`. Tests: `test/alerts-view.test.js` and `test/router.test.js`.

- **Alertas** (Alerts) (`#/notificacoes`): severity (info, warning, critical), state (open, acknowledged, resolved; dismissed separately), count, first and last occurrence, origin (routine, project, agent, job, detector). Filters by state and severity on the client (the screen loads 500 alerts with `include_dismissed=true` and filters without refetching; default "abertos e reconhecidos" (open and acknowledged)). **Ciente** (Acknowledge), **Chamar agente** (Call an agent) and **Dispensar** (Dismiss) only with the local session of hil (same pattern as the permissions panel: disabled buttons and notice with `mcmds cockpit-senha`; late 401/403 become the same notice). **Chamar agente** also applies to an acknowledged, resolved or dismissed alert: `POST /api/alerts/{id}/task` opens or reuses the task and the screen opens the same conversation modal as tasks (`taskConversation`). With no run yet, the modal already shows the request and the field to send. Sending follows the task dispatch: clicking **Enviar** (Send) requests the run. Closing the modal does not change the alert. Each alert has a collapsible **Entregas** (Deliveries): channel, pending/sent/failed/skipped, first notice or re-notice N, attempts, next attempt, error (fixed category from the server) and reason. The screen says that **sent = the provider accepted it; Telegram and email never confirm reading**. Notices: a clock that never ticked or stopped (`clock` of `GET /api/alerts`) and deliveries pending for more than 10 min (delivery step probably off). `?alerta=<id>` (link in the messages, integers only) opens the deliveries of that alert; it does not change state.
- **Canais** (Channels) (`#/notificacoes/canais`): bell (fixed: cannot be edited, turned off or deleted) and the registered ones. Create (born disabled; the body never carries `enabled`), edit (PATCH only of what changed), enable/disable, **Testar** (Test; only enqueues; sending belongs to the delivery step). The secret is only the **vault reference** (`z-vault://<ns>/<env>/<CHAVE>`): there is no password field, the screen shows the reference and never asks for or displays a value; a value that looks like a secret (Telegram token, PEM, `xox`, `sk-`) is rejected locally without being echoed, same as on the server. A disabled channel shows **Para ligar** (To enable; store the secret in the vault, test, check, enable; the delivery step must be on).
- **Regras e configuração** (Rules and settings) (`#/notificacoes/regras`): `notify_rules` rules (match by severity, type, routine, agent and project; the most specific wins; `channels: []` = history only, an explicit choice; "qualquer" (any) goes as `null`) and settings cards, each saving only its key: re-notice by severity and by type (1 to 168 h or "nunca" (never) = `null`), night silence (window, time zone, channels), silence by type or routine (duration of up to **24 h**, safety limit shown; existing ones are resent with the original `ate`, new ones become `agora + horas` (now + hours), with 1 min less at 24 h so as not to exceed the server limit), quota windows per provider, task deadlines in danger, detector deadlines and daily summary channels. The quota threshold band no longer has a card here (the server removed `quota_faixa` on 2026-12-06 and answers 422 if it comes): the tab carries a sentence with a link to **Configuração › Faixas** (Settings › Threshold bands), the user's single ruler in `/cockpit/config/`. The screen ignores a missing or unknown settings key and never breaks because of it. `quota_contas` and `entrega` appear read only. Lists (types, channels, routines) come from the API; local validation mirrors the server's and the 422 appears per field (`config.x` becomes `x`; a field with no place on screen goes to the general text).
- **Catálogo** (Catalog) (`#/notificacoes/catalogo`): detectors (name, mode, where it runs, what triggers it, types), alert types (title, default channels by severity, single event, "Ciente resolve" (acknowledging resolves)) and **Ainda não implementados** (Not yet implemented; from the API `not_implemented`; without a catalog, the fixed text from `agendamento.md`).
- **Empty state** explains what an alert is, re-notice, that there is no escalation and that the clock and delivery still need to be turned on by Hil. **Como funciona** (How it works) is collapsible. API text is always text (`h()`).
- **Menu counter**: there is no counter pattern in the menu or in the header, so none was created; the total of live ones appears in the header of the **Alertas** panel.

### API gaps

- **Deleting a channel**: there is no `DELETE alert-channels/{id}` (every `channel_dict` brings `removable: false`). The screen explains it and offers to disable.
- **Agent list** for the notice rule: the API does not return it; the screen uses the fixed list (`claude`, `codex`, `gemini`, `opencode`, `agy`), like `jobs_core.AGENTS`. Project is text (slug); the server checks that it exists.
- **Delivery on?** There is no signal of the last `notify --deliver` step (only the tick `clock`). The screen infers it from deliveries pending for more than 10 min.
- **Editing `quota_contas` and `entrega`** (including `link_base`) was left out of this part; the API accepts it, the screen only shows it.
- **Alert counter in the menu** depends on a counter pattern that does not exist yet.

## Display details

- **Notifications, catalog**: `kindLabel` uses the API title, then `KIND_LABEL` (includes `rotina.aviso`, `disco.enchendo`, `git.main_a_frente_de_prod`, `deploy.sem_backup`) and, for an unknown type, `humanizeId` (short text, never the long raw id). Detectors have `detectorLabel`. The "ainda não implementados" text without the API now holds only what the server still lists.
