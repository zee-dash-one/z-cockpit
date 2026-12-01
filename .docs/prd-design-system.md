---
id: cockpit.design.prd
title: "PRD: z-cockpit design system (index)"
summary: "Index of the design system PRD (draft): tokens, geometry, 18 components, screens, states, accessibility, pending decisions and prototype. Read it to find the right node before touching UI."
kind: index
tags: [design, prd, mapa]
parent: cockpit.design
status: draft
updated: 2026-12-28
---

# PRD — z-cockpit design system

## Context

PRD of the cockpit design system: a single vocabulary of color, type, shape, component and state, for the SPA, the portal and any platform. **Draft for Hil's decision (2026-12-01)**, with parts already DECIDED and applied (palette, typography, radii, visual language). The labels VERIFIED, DECISION, PENDING and PROPOSAL (defined in [vision](prd-design-system/visao.md#status-and-labels)) say how much each statement is worth. The doc is split into eight nodes under `prd-design-system/`; the old path remains the front door. Current interface standard: [principles](principios-ui.md).

## Map

| Node | What it contains | When to read it |
| --- | --- | --- |
| [visao.md](prd-design-system/visao.md) | status, labels, audience, scope, visual principles (sections 1 to 3) | when starting; to understand labels, audience, scope and principles |
| [fundamentos.md](prd-design-system/fundamentos.md) | colors, states, typography, space, radius, line, glow (section 4) | when writing CSS, tokens, colors, typography or checking contrast |
| [geometria.md](prd-design-system/geometria.md) | arcs, rules, layout by width, applied language (section 5) | when touching layout by width, outlines or decorative geometry |
| [componentes.md](prd-design-system/componentes.md) | contract of 18 components (section 6) | when creating or changing a component (read only that one) |
| [telas.md](prd-design-system/telas.md) | five screens and content priority (section 7) | when deciding what a screen shows and in which order |
| [estados-acessibilidade.md](prd-design-system/estados-acessibilidade.md) | states, accessibility, acceptance criteria (sections 8 to 10) | when handling error, staleness, focus, keyboard or reviewing criteria |
| [decisoes.md](prd-design-system/decisoes.md) | 8 pending decisions (section 11) | before implementing something marked as PENDING |
| [prototipo.md](prd-design-system/prototipo.md) | shell in web/shell, divergences and sources (sections 12 and 13) | when comparing with web/shell/index.html and checking divergences; sources |
