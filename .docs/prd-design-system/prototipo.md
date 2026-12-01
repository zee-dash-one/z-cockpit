---
id: cockpit.design.prd.prototipo
title: "Design system: reference prototype (web/shell) and sources"
summary: "The static shell web/shell/index.html by region and screen (frame, menus, blocks, Hoje, Portfólio, Agentes), divergences from the PRD and the source list. Read to compare screen and prototype."
kind: reference
tags: [design, prototipo, casca, fontes]
parent: cockpit.design.prd
status: draft
updated: 2026-12-28
---

# Design system: reference prototype (web/shell) and sources

## Context

Sections 12 and 13 of the PRD: the prototype is the reference for structure, copy and empty states in this phase (static HTML, no build and no API). It covers frame, menus and shortcuts, blocks, each screen, behavior and accessibility and, in [12.10](#1210-divergences-and-pending-items-of-this-section), the divergences from the PRD. The short version of the shell is in [shell](../design/casca.md). Sources in section 13.

## 12. Reference prototype (`web/shell/index.html`)

**Verified fact.** The prototype is the reference for structure, copy and empty states in this phase. It is static HTML, without a build and without an API. The decision record of this phase is in `.docs/design.md`, and this PRD incorporates it.

## 12.1 Frame

- Two regions: menu on the left (248 px) and main area. Full screen height (`100dvh`).
- Menu with three zones: **top** (brand with a 9 px violet dot and halo, subtitle "central de comando" (command center)); **middle** (the five screens, as buttons; the active one has the background of panel 2, a 2 px inner bar in the accent color and weight 600); **foot** ("Servidor" (Server), with the chip "sem coleta" (no collection) in amber, lines host, cpu, memória (memory), disco (disk), uptime and containers, all with an em dash, and the link "ver infra & quotas →" (see infra & quotas)).
- Main area header: on the left, `v0.1.0` with the word "casca" (shell); on the right, date (dd/mm/aaaa, i.e. day/month/year), time, language menu and user menu.
- Stage: 22 px padding. Each screen starts with a title (20 px, weight 600) and a sentence of up to 70 characters.
- Skip link to content, visible only on focus.

## 12.2 Menus and shortcuts

- Language: "PT-BR ▾". Note "Interface em português do Brasil." (Interface in Brazilian Portuguese.) English option disabled, with label "em breve" (coming soon).
- User: avatar with the initial, name "Melchior" (hidden below 430 px). Note: "Melchior aprova, edita e revela. MALICE e SIX só leem." (Melchior approves, edits and reveals. MALICE and SIX only read.) Preferências (Preferences) disabled ("em breve"). Trocar usuário (Switch user) disabled ("pendente" (pending)).
- Menus open on click, close with Escape (returning focus to the button) and on outside click. They use `aria-haspopup` and `aria-expanded`.
- Row menus (`⋯`) in Portfólio (Portfolio): Abrir detalhes (Open details), Ver bancos (View databases), Ver tarefas (View tasks). Editar próxima ação (Edit next action) and Arquivar projeto (Archive project) are disabled with "em breve".

## 12.3 Blocks and panels

- **Block** (`block`): 2 px left border in the section color, background with 7 % of the color over the panel and a soft gradient at the top. Uppercase title, 13 px, in the section color. Text in 13 px, muted. Footer with "· " in the section color and tabular number.
- **Panel** (`panel`): same treatment, with header (title and count on the right), 12 px subtitle and empty state.
- **Empty state:** dashed border, title "Sem dados" (No data) and a sentence on what will appear ("Cada linha trará gravidade, motivo, projeto e hora" (Each row will bring severity, reason, project and time)). It is the pattern for any data that does not exist yet.
- **Chip:** 10 px uppercase pill. Attention variant in amber.

## 12.4 Hoje (Today)

- Screen sentence: "Calcular, não curar: o que merece atenção agora e qual é o próximo passo de cada projeto ativo." (Calculate, don't curate: what deserves attention now and what the next step of each active project is.)
- **Hero:** two columns (focus and menu of the active ones). Over it, a dashed frame reserved for the highlight background, with the label "fundo de destaque · sem imagem" (highlight background · no image).
- **Focus:** 200 px circle with dashed border, initials "—" and the caption "captura do projeto" (project capture). Beside it, eyebrow "projeto em foco" (project in focus), name in 26 px, stage, three states (operation, movement and data) and the dashed box "próxima ação" (next action).
- **Active:** title "Projetos ativos" (Active projects) and count "— de 3" (— of 3). Three rows with a number in a circle, name, stage and two state dots with the label "operação e movimento desconhecidos" (operation and movement unknown). Link "ver portfólio →" (see portfolio).
- **Bottom band:** Atenções (Attentions) (amber panel, "— itens" (— items)) on the left; on the right, Agentes (Agents) (chip "sem coleta"; executions today, pending approvals, recent failures) and Projetos (Projects) (active, in the fridge, archived, total).
- Footer: "Casca visual. Nenhum coletor rodando; nenhum número foi inventado." (Visual shell. No collector running; no number was invented.)

## 12.5 Portfólio

- Sentence: "Todos os projetos, com o detalhe do escolhido acima e as ações de cada linha à direita." (All projects, with the chosen one's detail above and each row's actions on the right.)
- **Detail** (violet): eyebrow "projeto selecionado" (selected project), name in 22 px with ellipsis, "estágio — · ativo —" (stage — · active —), and a grid of six fields (remote, path, size, last activity, operation, movement). Note: "Repositório, site e cofre aparecem quando houver dados." (Repository, site and vault appear when there is data.)
- **Beside it:** Bancos do projeto (Project databases) (green, "— de —" (— of —)) and Tarefas (Tasks) (blue, "— abertas" (— open)), each with an empty state.
- **List:** columns of 24 px (number), name (1.4 fr), stage (80 px), active (54 px), health (72 px), next action (1 fr) and action (32 px). Selected row: accented border, inner bar and tinted background. Clicking selects the row; nothing is executed.
- Below 980 px, each row becomes two bands, with an uppercase label beside each value. The list header disappears.

## 12.6 Agentes de IA (AI agents)

- Sentence: "Os agentes à esquerda, com nome, apelido e uso da cota. À direita, a sessão com as urgências e as listas de todos eles." (Agents on the left, with name, nickname and quota use. On the right, the session with the urgent items and the lists of all of them.)
- **Left:** one card per agent. 52 px avatar with dashed border and title "Imagem do agente" (Agent image). Name in 19 px, state in small uppercase, nickname, usage line (`/usage` pill in mono, followed by used, limit, remaining, renews and monthly fee) and metadata (model, quota window, last execution).
- **Right:** "Sessão" (Session) panel (chip "todos os agentes" (all agents)), with "3 mais urgentes" (3 most urgent) (each item with a colored side marker, label 1º/2º/3º, text with detail and time). Below, five tabs: Execuções (Executions), Aprovações pendentes (Pending approvals), Erros (Errors), Logs and Histórico (History). The tabs use the ARIA tabs pattern, with arrows, Home and End.
- Empty texts per tab: Execuções ("quem rodou, quando, com qual modelo, duração e resultado" (who ran, when, with which model, duration and result)); Aprovações ("pedido, alvo, efeitos, risco e validade; aprovar exige inspeção e é ato do melchior" (request, target, effects, risk and validity; approving requires inspection and is melchior's act)); Erros ("falha, agente, tentativa e atalho para o log" (failure, agent, attempt and shortcut to the log)); Logs ("trechos recentes, com hora, agente e origem" (recent excerpts, with time, agent and origin)); Histórico ("conversas anteriores, por agente e por projeto" (previous conversations, by agent and by project)).
- Fixed note: "As listas são de leitura. Aprovar continua sendo ato do melchior, com inspeção antes." (The lists are read-only. Approving remains melchior's act, with inspection first.)

## 12.7 Infra & Quotas and Conhecimento (Knowledge)

- **Infra:** grid of blocks, each with its own section color: Host, Containers, Bancos SQLite (SQLite databases), Backups, Certificados (Certificates), Quotas de IA (AI quotas) and Cofre (Vault). All with "sem coleta", except Cofre, which has "sem dados · fase 2" (no data · phase 2).
- **Conhecimento:** grid with Decisões (Decisions) (wide block), Runbooks, Incidentes (Incidents) and Busca (Search), all with "sem dados".

## 12.8 Behavior and accessibility

- Hash navigation, with five routes. Hoje is the default, and an unknown route falls back to Hoje. The tab title changes to "z-cockpit · <tela>" (tela = screen).
- Visible focus on all controls (2 px outline). Tabs and menus with full keyboard support.
- Motion: `prefers-reduced-motion` turns off transitions and animations.
- Breakpoints: 1300, 1150, 980, 860 and 430 px. Below 860 px, the frame stacks: the menu becomes a band at the top, screens become buttons that wrap, the server block keeps only the header and there is no horizontal scrolling.

## 12.9 Rules of this phase (from `.docs/design.md`)

- No images: no project capture, no background, no texture.
- No percentage. A number only when there is a real metric, denominator and origin. Otherwise, an em dash.
- No invented data. Blocks say "sem dados" or "sem coleta".
- A number is allowed when it is an observable count (active against the limit of three, pending items, clock).
- No mandatory animation.

## 12.10 Divergences and pending items of this section

- **PENDING — Agentes:** `design.md` describes three numbers (state, pending items and failures), four summarized menus and switching between list and cards, saved in the browser. The prototype has "3 mais urgentes", five tabs and no switching. **Which one applies?**
- **RESOLVED — Section color:** the prototype uses a single tone (violet). The six previous tones were retired. See sections 4.3 and 11.1.
- **PENDING — Current phase vs target:** the specification asks for project capture, background and texture. `design.md` forbids all of that in this phase. This PRD treats what `design.md` says as the current phase, and what the specification asks for as the target.
- **IMPLEMENTATION DIVERGENCE:** `web/src` (SPA) was built from the specification, not from the prototype. It has a side rail, focus ring and three layouts of active projects, but it lacks the tabs, the row menu, the infrastructure blocks and the agent session of the prototype. Aligning it is work to be done, after the 12.10 decision on agents.

## 13. Sources

1. `/data/temp/Telas Z-cockpit/z-cockpit-especificacao.md` — visual and functional architecture specification, 12 sections.
2. `/data/temp/Telas Z-cockpit/z-cockpit-especificacao.pdf` — same specification, 7 pages, with an appendix of components and proposed palette. Text read in full; the appendix palette is the one used in this PRD.
3. `/data/temp/Telas Z-cockpit/Tela conceitual Cockpit.png` — reference image of the Hoje screen.
4. `/data/temp/Telas Z-cockpit/Anatomia da tela Cockpit.png` — text SVG with the screen regions. Misleading extension.
5. `/data/git/z-one/z-cockpit/web/shell/index.html` — HTML prototype of the shell, with all screens. See section 12.
6. `/data/git/z-one/z-cockpit/.docs/design.md` — record of the shell decisions and the rules of this phase. See section 12.9.

Support in the repo: `.docs/glossario.md`, `.docs/api.md`.
