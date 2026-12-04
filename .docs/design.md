---
id: cockpit.design
title: "Cockpit design and interface (index)"
summary: "Index of the design area: UI standard, design system PRD, visual shell, charts and modularization. Read to find the right doc before touching the interface."
kind: index
tags: [design, interface, ui, mapa]
parent: cockpit
status: stable
updated: 2026-12-29
---

# Cockpit design and interface

## Context

The cockpit's **design and interface** area: UI standard, design system PRD, visual shell, charts and component modularization. Structure choice: `design.md` stays at the same path and became the area index (`cockpit.design`); its old text (the shell) was moved, without rewriting, to [design/casca.md](design/casca.md). The other docs keep the old path: the large ones become an index plus children in a folder with the same name. Start with the standard ([principles](principios-ui.md)); the generic framework is in [zui.md](zui.md) and the SPA screens in [app-web.md](app-web.md).

## Map

| Node | What it has | When to read |
| --- | --- | --- |
| [principios-ui.md](principios-ui.md) | v2 front standard: ten principles, complementary rules, status component contract, chip inventory | when creating or reviewing any screen (prevails over older documents) |
| [prd-design-system.md](prd-design-system.md) | design system PRD (draft): tokens, geometry, components, screens, states, accessibility, pending items | when defining tokens, components or acceptance criteria |
| [design/casca.md](design/casca.md) | built visual shell (`web/shell`): regions, navigation, colors, rules of this phase | when touching the static shell |
| [padroes-graficos.md](padroes-graficos.md) | mirrored pattern for time series charts (current) | when designing or changing a chart |
| [componentes.md](componentes.md) | modularization and reuse: principles, ecosystem components, minimum contract, when to extract | when creating or extracting a component (zvault, znotify, sqlitehealth...) |
