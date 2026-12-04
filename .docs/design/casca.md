---
id: cockpit.design.casca
title: "Interface design: built visual shell"
summary: "Static web/shell: regions, hash navigation, colors and the Today, Portfolio and Agents screens, rules of this phase and what is left for later. Read when touching the shell or checking decisions."
kind: reference
tags: [design, casca, navegacao, telas]
parent: cockpit.design
status: stable
updated: 2026-12-28
---

# Interface design: visual shell

## Context

The cockpit's visual layer. The source specification is in `/data/temp/Telas Z-cockpit/` (outside the repository); this document records only what was **decided and built** here.

Built static shell (`web/shell/index.html`, published at `/cockpit/`): regions, hash navigation, colors, the **Hoje** (Today), **Portfólio** (Portfolio) and **Agentes de IA** (AI Agents) screens, rules of this phase and what is left for later. Read when touching the shell or checking what has already been decided and built. Palette and tokens in [PRD, foundations](../prd-design-system/fundamentos.md); the long description of the prototype in [PRD, prototype](../prd-design-system/prototipo.md).

## Current state: shell

`web/shell/index.html` — a static page, without a build and without an API. It is what nginx serves at `/cockpit/` (copy in `/opt/data/z-cockpit/www/index.html`).

The goal of this shell is to validate the frame, the navigation and the division of screens before connecting any data.

## Regions

Two regions: menu on the left, main area on the right.

| Region | Role |
| --- | --- |
| **1. Left menu** | full column, three zones |
| 1.1 top | title and subtitle |
| 1.2 middle (grows) | the five screens; the active one is marked and is the only one with an outline |
| 1.3 foot | infrastructure: network, backup, databases and certificates, with state, and a link to Infra & Quotas |
| **2. Main area** | header and stage |
| 2.1 header | version on the left; date, time, language and user (menu) on the right |
| Stage (`stage`) | the chosen page, loaded in the center |
| Sections (`block`) | the internal division of each screen, for now only with name and purpose |

Zone 1.3 follows the reference: it shows the infrastructure and says "sem coleta" (no collection) while there is no reading. Host, cpu, memory, disk and containers stay on the Infra & Quotas screen.

## Navigation

Five hash routes: `#/hoje`, `#/portfolio`, `#/agentes`, `#/infra`, `#/conhecimento`. Today is the default. Without JavaScript, only Today appears — the shell does not depend on script to be read.

## Colors and visual language

Palette from the specification (see `.docs/prd-design-system.md`, section 4.3). A single accent color, the focus lilac (`--focus`). State color (healthy, attention, failure, unknown) appears only when there is a state, always with text or a symbol. The six section colors of the first shell were retired.

The visual language follows `Tela conceitual Cockpit.png`: mono typography across the shell, thin curves in the background, menu with trail and icons, focus core with luminous arcs, chamfered cards and sections with an organic outline. Details in the PRD, section 5.4.

## Today screen

Follows `Tela conceitual Cockpit.png`, without images.

**Hero, three columns.**

- **Focus core:** ring with luminous arcs; inside, "projeto (foco)" (project (focus)), name, stage, operation and movement in segments, and the next action in a pill. Without a project, the name says "sem foco" (no focus).
- **Active projects (—/3):** three chamfered cards with icon, name, segmented indicator and "op — | mov —". A line with a dot connects the core to the card in focus. Link "ver portfólio →" (see portfolio).
- **Customizable background layer:** frame with corners and an image icon, and the text explaining that in this phase there is no image.

**Bottom band.** Today's attention items on the left; on the right, pending agents (with **Aprovar** (Approve) and **Recusar** (Refuse) disabled) and the rule of three ("ativos: —/3 | na geladeira: —", active / in the fridge).

Nothing is filled while there is no collection: names stay as dashes, segments empty and buttons disabled.

## Portfolio screen

**Detail of the chosen project.** On the left, name, stage, active, remote, path, size, last activity, operation, movement and next action. On the right, two panels: the project's databases (engine, size, integrity and age) and tasks (title, owner, due date and state).

**Project list.** Below, one row per project with name, stage, active, health and next action. The `⋯` button on the right opens the row menu: open details, see databases and see tasks; editing the next action and archiving stay disabled until writing exists.

Selecting a row only highlights the row and feeds the detail panel; nothing is executed. On narrow screens the rows become two bands, with a label next to each value.

## AI Agents screen

One card per agent, with a toggle between **lista** (list) and **cartões** (cards) at the top of the page (the choice is saved in the browser).

- **Left:** agent image (dashed frame while there is none), name, nickname and the `/usage` line with used, limit, remaining, renews and monthly fee. Below, model, quota window and last execution.
- **Right:** the three main numbers — state, pending items and failures — and four summarized menus: executions, pending approvals, errors and logs, history. Each row brings only the count; the full list opens when there is data.
- **List:** one agent per band, with the right column separated by a vertical line.
- **Cards:** two-column grid on wide screens; the right column moves below the agent with a horizontal line.
- On narrow screens the card stacks and the four menus sit in two columns.

Nothing is executed from this screen: the menus are read shortcuts. Approving remains an act of `melchior`, with inspection first.

## Rules of this phase

- **No images.** No project capture, no background, no texture.
- **No percentage.** Bar and number only when there is a real metric, denominator and origin. While there is none, a dash (`—`).
- **No invented data.** No block shows a value: all say "sem dados" (no data) or "sem coleta".
- **Numbers are allowed** when they are an observable count (active against the limit of three, pending items, time).
- **No mandatory animation**; `prefers-reduced-motion` turns off whatever there is.
- **Narrow screen** stacks: the menu becomes a band at the top, the screen list wraps into lines, the server block keeps only the header ("Servidor · sem coleta", Server · no collection), the sections sit in one column and there is no horizontal scrolling.

## What is left for later

- Focus controller and core with a real project (Today).
- Inspection surface (`DetailSurface`) for approvals and details.
- Project list with inline editing and the real rule of three.
- Percentage, project image, custom background and decorative geometry — only after an explicit decision and with data to support it.
