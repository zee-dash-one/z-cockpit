---
id: cockpit.web
title: "Web app (front end connected to the API)"
summary: "Index of the web/app front end in ES modules: shell, routes, libs, screens (Today, Infra, Routines, Knowledge, Notifications, bell, permissions), CRUD, tests. Read when touching any cockpit screen."
kind: index
tags: [web, app, front, mapa]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Web app (front end connected to the API)

## Context

New cockpit front end, alongside the `web/shell/` prototype. It reads the real API and uses zui for all components. Published at **`/cockpit/app/`**; since 2026-12-12 the root `/cockpit/` answers 301 to `/cockpit/app/` (the old `www/index.html` remains only as a backup).

zui is published at `/cockpit/zui/` from the `dist/` of the zui project; the app uses only that published path.

Each screen and each subject has its own node: read only the one for the screen you are going to change.

## Map

| Node | Contents | When to read |
| --- | --- | --- |
| [casca.md](app-web/casca.md) | shell, hash routes, behavior, known limits | when touching a route or the router |
| [libs.md](app-web/libs.md) | `lib/*` and live updating | when touching a library or the refresh rate |
| [endpoints.md](app-web/endpoints.md) | screen -> reads and writes, orbit map | when checking a screen's route |
| [infra.md](app-web/infra.md) | Infra & Quotas, InfraPulse, Turbo Watcher | when touching `#/infra` |
| [infra-grafico.md](app-web/infra-grafico.md) | traffic chart and mirrored pattern | when touching a chart |
| [conhecimento.md](app-web/conhecimento.md) | Knowledge screen: leveled tree, search, reader, safe Markdown and doc management (editor, **Salvar** (Save)) | when touching `#/conhecimento` |
| [fluxo-projeto.md](app-web/fluxo-projeto.md) | project flow: **Novo projeto** (New project), default sequence, **Executar com OpenCode** (Run with OpenCode), **Aprovar** (Approve) | when touching Portfolio, `api_projects`, `scaffold` or the runner |
| [gestao-agentes.md](app-web/gestao-agentes.md) | design (not built): add and manage agents by known types | before touching the agent list |
| [rotinas.md](app-web/rotinas.md) | Routines screen | when touching `#/rotinas` |
| [notificacoes.md](app-web/notificacoes.md) | Notifications screen | when touching alerts, channels, rules |
| [sininho.md](app-web/sininho.md) | top bar bell | when touching `lib/bell.js` |
| [permissoes.md](app-web/permissoes.md) | agent permissions panel | when touching run-grant |
| [atribuir-tarefa.md](app-web/atribuir-tarefa.md) | assignment menu and modal | when touching task assignment |
| [crud.md](app-web/crud.md) | write rules and forms | when creating a form |
| [editor-documento.md](app-web/editor-documento.md) | standard text editing screen (z-docedit): **Markdown** and **Prévia** (Preview) editable tabs | when creating or changing a screen that edits text |
| [testes.md](app-web/testes.md) | tests and publishing | before testing or publishing |

## Example: read just one screen

Task: "change column X of the Routines screen".

```sh
python3 zk show cockpit.web.rotinas --toc
python3 zk show cockpit.web.rotinas --section routines-screen
python3 zk show cockpit.web.endpoints --section screens-and-endpoints   # only if you need the route
```

Interface standard in [principios-ui.md](principios-ui.md); charts in [padroes-graficos.md](padroes-graficos.md).
