---
id: cockpit.zui.decisoes
title: "zui: decisões, ordem de trabalho e pendências de construção"
summary: "Decisões do zui: nome, BEM, camadas CSS, tokens, espaçamento, grid, formas, famílias de componentes, JS; ordem de trabalho. Leia ao criar ou renomear componente."
kind: decision
tags: [zui, design-system, decisoes, tokens]
parent: cockpit.zui
status: stable
updated: 2026-12-06
---

# zui: decisões, ordem de trabalho e pendências de construção

## Contexto

Decisões de desenho do zui (nome `zui`, prefixo `z-`, BEM leve, camadas `@layer`, tokens `--z-*`, escala de 4 px, grid, forma dos cantos, famílias de componentes, `zui.js`), a ordem de trabalho e o que ficou para quem constrói. Itens marcados "minha proposta" são do Claude, ainda sujeitos ao Hil. Leia ao criar, renomear ou unificar componente. Estado de cada plano em [estado.md](estado.md).

## Nome e prefixo

- Nome: **zui** (decisão do Hil).
- Prefixo de classe `z-`, de variável `--z-`, de atributo `data-z`. *(Minha proposta.)*

## Convenção de nomes *(minha proposta)*

BEM leve:

- bloco: `z-btn`, `z-panel`, `z-list`
- elemento: `z-panel__head`, `z-panel__body`, `z-list__item`
- modificador: `z-btn--primary`, `z-list--tree`, `z-panel--tone`

**Estado vem de ARIA ou atributo, nunca de classe:** `aria-pressed`, `aria-busy`, `aria-expanded`, `aria-selected`, `aria-current`, `aria-invalid`, `disabled`, `data-state="done|current|todo"`. Estados forçados só para documentação (`is-hover`, `is-focus`) ficam numa camada `zui.docs`, fora do `dist/zui.css`.

## Estrutura

```
packages/zui/
  src/
    tokens/      color, type, space, shape, motion, elevation (glow), opacity
    base/        reset, typography, focus, scrollbar
    layout/      container, grid, stack, cluster
    shape/       motor de recorte dos cantos (polígonos --z-clip, --z-clip-fill, --z-ring-1, --z-ring-2)
    components/  um arquivo por componente (CSS) + um módulo JS quando precisar
    fonts/       @font-face opcional (IBM Plex Mono, Space Grotesk, Inter) + licenças
  docs/          página viva (a atual Design system), consumindo dist/
  build.mjs      junta src/ em dist/, na ordem das camadas; Node puro
  dist/          zui.css, zui-fonts.css, zui.js, components/*.js, fonts/
```

## Camadas de CSS

```css
@layer zui.tokens, zui.base, zui.layout, zui.shape, zui.components, zui.utilities;
```

Tudo do zui fica dentro de `zui.*`. O CSS do projeto, fora de camada, sempre ganha.

## Tokens

Renomeados para `--z-*`, mantendo valores:

- cor: estruturais, texto, acento (lavanda), semânticas (`--z-ok`, `--z-warn`, `--z-fail`, `--z-fail-text`, `--z-fail-dark`), gráficos, opacidades, `--z-pick` (tarja), `--z-band`
- tipografia: escala `text.*` (display, h1–h4, body, label, caption, code) e famílias `--z-font-mono|geo|sans`
- movimento: `--z-dur-fast` 400 ms, `--z-dur-med` 800 ms, `--z-dur-slow` 1600 ms, `--z-ease`, `--z-glow-in`, `--z-glow-out`
- forma: `--z-corner` (tamanho do canto do componente) e os fatores por canto

## Espaçamento *(minha proposta)*

Escala de 4 px: `--z-space-1` 4 · `2` 8 · `3` 12 · `4` 16 · `5` 20 · `6` 24 · `8` 32 · `10` 40 · `12` 48.

- Respiro interno de painel e das linhas divisórias: `--z-inset` = `--z-space-5` (20 px). Hoje é 18 px; sobe 2 px para cair na escala.
- Espaço entre cabeçalho de painel e conteúdo: `--z-space-4`.
- Nenhum `padding`, `margin` ou `gap` com número solto nos componentes; só tokens.
- Linhas divisórias: uma cor (`--z-divider`) e sempre com respiro de `--z-inset` dentro de painéis. Tabelas são exceção (linhas de ponta a ponta).

## Grid *(minha proposta)*

- `z-container`: largura máxima e gutter lateral.
- `z-grid`: 12 colunas, `gap` por token (`z-grid--gap-4`). Filhos com `z-col-{1..12}`; por breakpoint `z-col-sm-*`, `z-col-md-*`, `z-col-lg-*`.
- `z-grid--auto`: colunas automáticas por largura mínima (`--z-grid-min`), como o `ds-grid` atual.
- Breakpoints: `sm` 640, `md` 960, `lg` 1280.
- `z-stack` (vertical com gap) e `z-cluster` (linha que quebra, com gap) para composição pequena.

## Forma dos cantos

- `html[data-z-shape="chamfer|semi|round|square"]`, padrão `chamfer`. Substitui `data-forma` (valores em inglês).
- O motor atual (polígonos de 20 pontos, fatores por canto registrados com `@property` e transição rápida) vira `src/shape/`. Componente só declara `--z-corner` e usa `--z-clip`, `--z-clip-fill`, `--z-ring-1` ou `--z-ring-2`.
- Componentes com forma própria (botão `--cut`, setas de etapas) usam as listas de pontos por canto (`--z-pts-tl` etc.).

## Famílias de componentes (unificação)

| Componente zui | Junta o que hoje é |
| --- | --- |
| `z-btn` (+ `--primary --ghost --danger --link --cut`, tamanhos, `--icon`, `z-btn-group`) | `.btn`, `.bw`, `.ibw`, ícone de lista com ações (vira `z-btn--icon` com `aria-hidden` e sem ação) |
| `z-field` + `z-input`, `z-textarea`, `z-select`, `z-combobox`, `z-multiselect`, `z-stepper`, `z-range`, `z-color`, `z-file`, `z-check`, `z-radio`, `z-switch` | `.field`, `.ctl`, `.cw/.cwb`, `.affix`, `.combo`, `.mlist`, `.chk/.rad/.sw` |
| `z-option` | `.lopt`, `.sopt`, `.mopt`, `.combo-opt` (um item de escolha só) |
| `z-panel` (+ `__head __body __foot`, `--frame` moldura dupla, `--tone` com cor) | `.fset`, `.tpanel`, `.mpanel`, `.cpanel`, `.ds-form`, `.dframe`, `.acc`, `.combo-panel`, moldura do `.pgn` |
| `z-list` (+ `--ordered --bullet --compact --actions --tree --timeline`) | `.ls-*`, `.tree/.tn`, `.tl`, `.attn-list`, `.kv`, `.crw` |
| `z-table` | `.tbl`, `.tbar`, `.tfoot` |
| `z-tabs` | `.tabs` |
| `z-pagination` | `.pgn` |
| `z-accordion` | `.acc` (sobre `z-panel`) |
| `z-alert` | `.alert` (sobre `z-panel--tone`) |
| `z-dialog` | `dialog.modal`, `.mpanel`, `.m-*` |
| `z-chip` | `.pill`, `.chip`, `.tag`, `.st` |
| `z-progress`, `z-steps`, `z-meter`, `z-gauge` | `progress`, `.pbar`, `.steps`, `.chevs`, `.rmeter`, `.gauge`, `meter` |
| `z-swatch` | `.cs`, `.oct/.edge` usados como amostra |

As classes `.oct` e `.edge` deixam de ser API pública; viram detalhe interno do motor de forma.

## JS *(minha proposta)*

- `zui.js` (módulo ES) liga sozinho tudo que tem `data-z="..."` ao carregar e expõe `zui.init(root)` para conteúdo inserido depois.
- Um módulo por componente em `components/*.js`, cada um com `init(el)` e `destroy(el)`, importável sozinho.
- Sem dependência, sem estado global além de um `WeakMap` por elemento. Escolha de forma dos cantos lembrada em `localStorage` só se o projeto pedir (`data-z-shape-persist`).

## Documentação

- `packages/zui/docs/index.html` é a página Design system atual, migrada para as classes `z-*` e consumindo `../dist/`.
- Cada componente: exemplo, marcação copiável, estados, ARIA e teclado.
- `.docs/zui.md` (este arquivo) guarda as decisões; o README do pacote, o uso.

## Cockpit como cliente

- A casca (`web/shell/index.html`) passa a carregar `zui.css` e `zui.js` e mantém só o CSS do app (Hoje, Portfólio, Agentes, menu lateral), escrito com tokens e peças do zui.
- Publicação: `dist/` copiado para `/opt/data/z-cockpit/www/zui/`, com backup, como a casca hoje.

## Ordem de trabalho *(minha proposta)*

1. Esqueleto do pacote, build, tokens, base, motor de forma e grid. Página de docs vazia consumindo `dist/`.
2. Componentes, uma família por vez (botão, campo, painel, lista, tabela, navegação, feedback, diálogo), migrando a seção correspondente da página de docs.
3. Casca do cockpit consome o zui; CSS do app reescrito com tokens; CSS embutido sai do `index.html`.
4. Comparação visual: capturas da página antiga e da nova nas quatro formas de canto, por aba.

## O que fica para quem constrói

- Ordem exata das famílias dentro do passo 2.
- Valores finais de largura de `z-container` e de `--z-grid-min`.
- Formato dos exemplos copiáveis na página de docs.
- Ajustes visuais de 1 a 2 px que a escala de espaçamento provocar, desde que registrados.
