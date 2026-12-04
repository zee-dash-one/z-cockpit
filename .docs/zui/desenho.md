---
id: cockpit.zui.desenho
title: "zui: intent, goals and constraints"
summary: "Why zui exists: intent, goals, out of scope, anti-goals, constraints and approaches considered. Read it before proposing something that changes the direction of the framework."
kind: guide
tags: [zui, design-system, intencao]
parent: cockpit.zui
status: stable
updated: 2026-12-28
---

# zui: intent, goals and constraints

## Context

Design approved on 2026-12-02 for zui, the generic interface framework extracted from the cockpit design system (the cockpit is the first client). This node brings the why: intent, goals, what is left out, anti-goals and the approaches evaluated. Read it before proposing a change of direction. The concrete choices are in [decisoes.md](decisoes.md).

## Intent

Turn the cockpit design system into a **generic** framework that any web project producing HTML and CSS can import. The cockpit becomes the first client, not the owner. The visual identity stays the same (modern terminal, chamfers, lavender, 1px gradient borders, mono). What changes is the organization:

- **One component per use.** What looks like a button is a button; what looks like a panel is a panel; what looks like a list is a list. The parallel variants that do the same thing with their own markup go away.
- **Semantic names.** The class says what the thing is (`z-panel__head`), not an abbreviation (`lcap`, `tn`, `crw`).
- **Standardized spacing** by token scale, with no loose values.
- **Grid**, which does not exist today.
- **Separate files:** CSS, JS, components and documentation, instead of a 320 KB HTML.

## Goals

1. Import with one line of CSS and, if behavior is wanted, one of JS. No build in the consuming project.
2. Same appearance as the current Design system page, in the four corner shapes, except for the normalizations described here.
3. Every component documented in a living page that consumes its own `dist/`.
4. Accessible (WCAG AA): contrast, visible focus, correct ARIA, keyboard, reduced motion.
5. Switch the corner shape theme with an attribute on `<html>`, as today.

## Out of scope (for now)

- Light theme.
- Web Components and per-framework wrappers (Svelte, React).
- Publishing to npm and a repository of its own (comes when there is a second project, rule of `.docs/componentes.md`).
- Migrating the Svelte SPA (`web/src/`); it adopts zui later.
- Old browsers.

## Anti-goals (a failure even if it works)

- Requiring a build, Node or bundler from whoever imports it.
- A component that does not render without JS. JS only enhances; without it the HTML stays readable and usable.
- Cockpit-specific things inside zui (Hoje (Today) cards, project list, agents). That stays in the app CSS, assembled with zui pieces.
- Unintended visual regression.
- zui CSS that can only be beaten with `!important`.

## Constraints

- Current browsers (recent Chrome, Edge, Firefox, Safari): `@layer`, `@property`, `:has()`, `clip-path`, native nesting.
- Zero runtime dependencies. The build script of zui itself is pure Node, with no package.
- zui code, class names and comments and documentation in English (rule of `AGENTS.md`).
- No secrets, network calls or global state beyond what the component needs.

## Approaches considered

| Approach | Trade-off | Decision |
| --- | --- | --- |
| **A. Native CSS + progressive enhancement JS** | Imports with `<link>` and `<script type="module">` in any stack; reuses almost everything. Requires following the documented markup. | **Chosen by Hil.** |
| B. Web Components | Encapsulates, but the shadow DOM traps the CSS (theme and corner shape from outside get hard) and forces rewriting almost everything. | Discarded. |
| C. Sass/PostCSS with build | Mixins, but native CSS already covers variables, nesting and layers; creates a tool dependency to edit. | Discarded. |
