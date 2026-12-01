---
id: cockpit.design.prd.visao
title: "Design system: vision, scope and visual principles"
summary: "PRD status and labels, who uses it, problem, goal, scope and the nine visual principles. Read it first, before any decision about color, shape or component."
kind: reference
tags: [design, prd, principios, escopo]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: vision, scope and visual principles

## Context

Starting point of the design system PRD: what the document is (a draft for Hil's decision, dated 2026-12-01), what the labels VERIFIED, DECISION, PENDING and PROPOSAL mean, who the cockpit is made for, what is in and out of scope, and the nine visual principles. Read it before the other PRD nodes; the concrete values are in [foundations](fundamentos.md).

## Status and labels

Status: draft for Hil's decision. Date: 2026-12-01.

Labels used in this document:

- **VERIFIED**: it is in the sources (section 12) or in the repo files.
- **DECISION**: already made by Hil.
- **PENDING**: not decided. Do not implement before the decision.
- **PROPOSAL**: value or rule suggested in this PRD, with no source. Needs validation.

Note on the sources: the text of the specification PDF could not be extracted in this environment (no PDF reader). The PDF palette was taken from Hil's request. The components `ProjectPreview`, `NextActionEditor` and `FreshnessIndicator` do not appear in the list in section 9 of the `.md`. They were described from the behavior in the specification (sections 4 and 6). Check against the PDF appendix.

## 1. Vision and audience

### Who uses it

- **VERIFIED** Hil, owner of everything. Uses the cockpit as the personal command center of the homelab (spec 1; glossary).
- **VERIFIED** Registered agents read the cockpit through the API. Reader agents do not approve or obtain secrets (spec 5). Agents do not use the visual interface.

### Problem

- **VERIFIED** Deciding what to do now and what the next action is. Not reading reports (spec 1).
- The state of the homelab, the projects and the agents is scattered. The cockpit gathers it and shows what needs a decision.

### Goal of the design system

Provide a single vocabulary of color, type, shape, component and state. That way, every screen says the same thing the same way. The design system covers the five screens of the specification and must serve the SPA, the portal and any other platform.

- **DECISION** (Hil's memory): what applies to the PC app applies to the web/PWA and to any other platform. Tokens and components are defined without depending on a stack.

### Product principles

1. Hil decides. The interface proposes, never executes on its own.
2. Observed data is different from a human decision (spec 2).
3. Never invent the current state. On failure, show the last observation, its age and the reason (spec 8).
4. No secrets on screen. The cockpit only shows authorized vault metadata (spec 8).
5. All interface text in Portuguese (spec 1).

## 2. Scope and out of scope

### In scope

- Tokens: color, typography, spacing, radius, line, glow, transition, depth.
- Decorative geometry and responsive composition.
- The 18 components of section 6.
- State and feedback patterns (section 8).
- Accessibility and responsiveness rules.
- Visual behavior of each of the five screens: what appears first.

### Out of scope

- Data engine, collectors and runner (spec 5). The design system receives view models.
- Authentication and grants. **VERIFIED** the API does not enforce them yet (api.md).
- Business rules of projects and agents. Generic components do not know them (spec 9).
- Vault and passwords. The CUBU login vault stays separate (spec 8).
- Choice of framework. The spec is stack independent (spec 1).
- Sample data from the concept image (UZStore, Homelab, percentages, "Online", "válidos" (valid)). **DECISION** they are illustrative and do not go into the database or production fixtures.

## 3. Visual principles

Derived from the specification (sections 3 and 7). **VERIFIED** unless noted.

1. **Focus before report.** One project in focus, one next action. The rest stays in the periphery.
2. **Nearly monochrome aesthetic.** Bluish dark background, lilac as the only accent. Semantic color only for severity.
3. **Progressive disclosure.** Only the main selection gets a luminous outline, higher contrast and enlarged details. Extensive detail goes to the contextual surface (`ContextDetail`), not inside the core.
4. **Color never alone.** Every semantic color comes with text or a symbol.
5. **No fictitious percentage.** Bar and number only with a real metric, denominator and origin. Without that, an em dash (`—`). Observable count numbers are allowed (design.md).
6. **No anime images or Japanese text by default.** The background image is the user's choice. A project capture is static, previously obtained or supplied.
7. **Open shapes, thin lines.** Avoid repeated boxes, excessive glow and decorative backgrounds that compete with text.
8. **Short, interruptible motion.** No mandatory continuous animation. Respect reduced motion.
9. **Geometry is decorative.** Removing the geometry does not prevent use.
