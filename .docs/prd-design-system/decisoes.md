---
id: cockpit.design.prd.decisoes
title: "Design system: Hil's pending decisions (8 items)"
summary: "Eight open PRD decisions (palette, fridge vs parking lot, limit of three active, requests, background and theme, percentages, health in the API, components). Read before implementing any of them."
kind: decision
tags: [design, decisoes, pendencias]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: Hil's pending decisions (8 items)

## Context

Section 11 of the PRD: each item brings facts, options and recommendation. Rule of the document: PENDING is not implemented before Hil's decision. Some may have been resolved later in the code (the palette, for example, is DECIDED in [4.3](fundamentos.md#43-adopted-palette)); check the current state before treating an item as open.

## 11. Hil's pending decisions

### 1. Palette

- **Facts:** spec and portal have different values (sections 4.1 and 4.2). The current shell uses a third palette of six section colors.
- **Options:**
  - A. Specification palette (background `#101219`, accent `#B7AEDC`, green `#83AA95`, amber `#C0A16E`, red `#C98285`).
  - B. Portal palette (background `#10131b`, accent `#b8a3ff`, green `#77dfb0`, amber `#f3ce84`, red `#ff7b8a`).
  - C. Hybrid: specification background and accent, portal semantic colors.
- **DECIDED (2026-12-01): A.** See section 4.3. The six section tones of the shell are retired in the prototype `web/shell/index.html`, which uses a single tone.

### 2. Name: "Geladeira" (fridge) or "parking lot"

- **Facts:** the interface (image and spec) says "geladeira". The glossary and the API say `parking_lot`. The glossary does not define the term.
- **Options:** A. Interface "Geladeira", code `parking_lot`. B. Everything "parking lot". C. Everything "Geladeira", including the API.
- **Recommendation:** A. Interface text in Portuguese, stable technical name in the API (`parking_lot` does not change). Record "Geladeira" in the glossary as an interface term. This PRD does not change the glossary. **PENDING.**

### 3. Limit of three active: in the API or only in the interface

- **Facts:** the spec requires an explicit choice of which project to remove, with no automatic replacement. The API today warns and does not block (`warnings`).
- **Options:** A. Only in the interface. B. In the API: refuses activating the fourth without naming the project to remove (409 or 422). C. Interface with the choice, API accepts a single operation "activate X and remove Y".
- **Recommendation:** C. The interface alone lets agents and scripts bypass the limit. The single operation keeps the rule in one place. Meanwhile, the interface blocks and the API keeps only warning. That is a behavior different from the current API and needs its own task. **PENDING.**

### 4. Role of agent requests

- **Facts:** the glossary defines **Proposta** (proposal) as a task suggested by an agent without the create action. The spec defines **Solicitação** (request) (operational action with target, effects, scope, validity and separate execution). The planned API has `jobs` with `approve`.
- **Options:** A. `AgentInbox` shows only task proposals. B. Shows proposals and execution requests, with distinct types. C. Only execution requests.
- **Recommendation:** B, with a type badge on each item, because approving a proposal creates a task and approving a request authorizes an action. The consequences differ and the text must say which. In the first version, only proposals exist in the API; the rest appears as "sem coleta" (no collection). **PENDING.**

### 5. Background and theme preferences

- **Facts:** the spec asks for base color, optional image, opacity, position, intensity and restore default. Preferences are kept separate and without secrets (spec 5). The API only stores `today_layout` today. The current shell has no image (design.md).
- **Options:** A. Only a fixed base color in this phase. B. Background image with adjustments, kept in the browser. C. Kept on the server, to apply on all devices.
- **Recommendation:** A now. When there is an image, C, so it applies on the PC and the PWA (parity between platforms). Requires a preferences route (today only `today_layout`). Light theme: do not propose it in this phase, the spec only describes the dark one. **PENDING.**

### 6. Percentages and bars

- **Facts:** the image shows "Operacional" (Operational) and "Progresso" (Progress) bars. The spec only accepts them with a real metric, denominator and origin. No such metric exists in the API.
- **Options:** A. No bars until there is a metric. B. Qualitative arc (state, no number).
- **Recommendation:** B in the core, A for numbers. **PENDING.**

### 7. Operational health and movement in the API

- **Facts:** the API returns `rag`. The spec asks for operational health (five states), movement (four) and freshness.
- **Recommendation:** open a task to expose the axes. Until then, show "sem coleta". **PENDING.**

### 8. Components `ProjectPreview`, `NextActionEditor` and `FreshnessIndicator`

- **Fact:** they are not in section 9 of the `.md`. They were included from the request.
- **Options:** A. Keep the three as components. B. Treat `NextActionEditor` as a use of `InlineEditor` and `FreshnessIndicator` as a variant of `FreshnessLabel`.
- **Recommendation:** B for the last two, because the spec says not to create abstractions from superficial similarity. Keep `ProjectPreview`. Check the PDF appendix. **PENDING.**
