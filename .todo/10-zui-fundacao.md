# 10 — zui, plano 1: fundação

> **Para agentes:** sub-skill obrigatória: superpowers:subagent-driven-development (recomendado) ou superpowers:executing-plans. Passos com checkbox (`- [ ]`).

**Objetivo:** criar o pacote `packages/zui/` com build, tokens, base, motor de forma dos cantos, grid e uma página de docs que consome o `dist/`. Ainda sem componentes.

**Arquitetura:** CSS nativo separado por pasta, juntado por `build.mjs` (Node puro) em `dist/zui.css`, cada pasta numa camada `@layer zui.*`. O motor de forma é gerado no build a partir de `tools/shape.mjs`, para quem usar o pacote não depender de script. O JS é um registro de módulos ligados por `data-z`.

**Tecnologia:** CSS (`@layer`, `@property`, nesting), JS ES modules, Node 24 (`node:test`, `node:fs`), sem dependências.

**Desenho:** [`.docs/zui.md`](../.docs/zui.md). Leia antes; este plano não repete as razões.

**Planos seguintes** (cada um escrito quando o anterior fechar):
- 11 — componentes, uma família por vez (botão → campo → painel → lista → tabela → navegação → feedback → diálogo), migrando a seção da página de docs.
- 12 — casca do cockpit consome o zui; CSS do app reescrito com tokens.
- 13 — comparação visual nas quatro formas de canto e publicação.

## Restrições globais

- Prefixo `z-` (classe), `--z-` (variável), `data-z` (atributo). Nenhuma classe sem prefixo em `dist/zui.css`.
- Ordem das camadas: `@layer zui.tokens, zui.base, zui.layout, zui.shape, zui.components, zui.utilities;`
- Zero dependência no `package.json`, em runtime e no build.
- Espaçamento só por token: `--z-space-1` 4px · `2` 8px · `3` 12px · `4` 16px · `5` 20px · `6` 24px · `8` 32px · `10` 40px · `12` 48px. `--z-inset` = `var(--z-space-5)`.
- Movimento: `--z-dur-fast` 400ms, `--z-dur-med` 800ms, `--z-dur-slow` 1600ms, `--z-ease` `cubic-bezier(.2, .8, .2, 1)`. Movimento reduzido zera os três tempos.
- Breakpoints do grid: `sm` 640px, `md` 960px, `lg` 1280px (mobile first, `min-width`).
- Forma: `html[data-z-shape="chamfer|semi|round|square"]`, padrão `chamfer`.
- Código e comentários em inglês; README e docs em português.
- Commit só quando o Hil pedir (regra do `AGENTS.md`). Os passos "Commit" abaixo ficam como ponto de parada, não como ação automática.

## Foco de revisão

Casos que o desenho implica e que nenhum teste de unidade cobre sozinho; cada um tem verificação na tarefa dona.

1. **CSS do projeto vence o zui sem `!important`** (camadas). Verificado na Tarefa 6: uma regra fora de camada muda a cor de um token.
2. **Página sem JS** continua legível e com grid funcionando. Verificado na Tarefa 6, abrindo a docs com o script removido.
3. **Troca de forma anima** e respeita movimento reduzido. Verificado na Tarefa 5 (amostra de `--z-k-tl` no meio da transição) e na Tarefa 6 (`prefers-reduced-motion`).
4. **Grid em tela estreita**: sem rolagem horizontal a 375px e filhos sem classe ocupam a linha toda. Verificado na Tarefa 4.
5. **Conteúdo inserido depois** liga com `zui.init(root)` e não liga duas vezes. Teste na Tarefa 5.

---

## Estrutura de arquivos

```
packages/zui/
  package.json            nome "zui", versão 0.1.0, "type": "module", scripts build/test
  build.mjs               junta src/ em dist/; gera a camada de forma
  tools/shape.mjs         matemática dos polígonos dos cantos (pura, testável)
  tools/lint.mjs          regras sobre o CSS (prefixo, espaçamento só por token)
  src/tokens/  color.css type.css space.css motion.css opacity.css shape.css
  src/base/    reset.css typography.css focus.css scrollbar.css
  src/layout/  container.css grid.css stack.css cluster.css
  src/shape/   shape.css            (utilitário .z-shape; marcador @shape)
  src/utilities/ gap.css            (.z-gap-N)
  src/fonts/   fonts.css + woff2 + licenças (copiados de web/shell/fonts/)
  src/js/      zui.js (registro) · shape-switch.js
  docs/index.html         página viva da fundação
  test/        shape.test.mjs build.test.mjs lint.test.mjs registry.test.mjs
  README.md               uso, em português
  dist/                   gerado (não editar)
```

---

### Tarefa 1: esqueleto e build

**Arquivos:** criar `packages/zui/package.json`, `build.mjs`, `test/build.test.mjs`, `src/tokens/space.css` (só para ter conteúdo), `README.md`.

**Interfaces:**
- Produz: `build({ src, dist }): Promise<{ css: string, files: string[] }>`, exportada por `build.mjs`; executar `node build.mjs` grava `dist/`.
- Produz: `LAYERS = ['tokens', 'base', 'layout', 'shape', 'components', 'utilities']` (exportada). Cada pasta de `src/` com esse nome vira `@layer zui.<nome> { … }`, arquivos em ordem alfabética dentro da pasta.

- [ ] **Passo 1: teste que falha** (`test/build.test.mjs`)
  - `build gera dist/zui.css começando pela declaração de camadas`: a primeira linha não vazia é exatamente `@layer zui.tokens, zui.base, zui.layout, zui.shape, zui.components, zui.utilities;`
  - `cada arquivo de src entra uma vez, na camada da sua pasta`: para `src/tokens/space.css`, o CSS contém `@layer zui.tokens {` seguido do conteúdo do arquivo e a origem `/* src/tokens/space.css */`.
  - `pastas ausentes não quebram o build`: `build()` com `src` só com `tokens/` termina sem erro.
- [ ] **Passo 2:** `node --test packages/zui/test/` → falha por `build.mjs` inexistente.
- [ ] **Passo 3:** implementar `build.mjs` com `node:fs/promises` (ler pastas na ordem de `LAYERS`, embrulhar, gravar `dist/zui.css`). `package.json` com `"scripts": { "build": "node build.mjs", "test": "node --test test/" }` e sem `dependencies`.
- [ ] **Passo 4:** testes passam. `README.md` explica `node build.mjs` e as duas linhas de importação (`<link rel="stylesheet" href="zui.css">`, `<script type="module" src="zui.js">`).
- [ ] **Passo 5: commit** (se o Hil pedir) — `build(zui): add package skeleton and layered css build`.

### Tarefa 2: tokens e base

**Arquivos:** criar `src/tokens/color.css`, `type.css`, `space.css`, `motion.css`, `opacity.css`; `src/base/*.css`; `src/fonts/` (copiar os 5 `.woff2` e as 4 licenças de `web/shell/fonts/`, mais `fonts.css`); `tools/lint.mjs`; `test/lint.test.mjs`. O build passa a gerar `dist/zui-fonts.css` e copiar `dist/fonts/`.

**Interfaces:**
- Produz os tokens. Renomear os valores do `:root` atual de `web/shell/index.html` (linhas 27 a 106) assim, **sem mudar valor**:

  | atual | zui |
  | --- | --- |
  | `--bg-deep --bg --surface --panel --surface-hover --surface-selected` | `--z-bg-deep --z-bg --z-surface --z-elevated --z-surface-hover --z-surface-selected` |
  | `--border-subtle --border-default --line --line-strong --geometry` | `--z-border-subtle --z-border --z-divider --z-line-strong --z-geometry` |
  | `--text --muted --faint --off --text-focus` | `--z-text --z-text-2 --z-text-3 --z-text-off --z-text-focus` |
  | `--accent-primary/-hover/-pressed/-muted/-focus`, `--focus --focus-glow --focus-soft` | `--z-accent --z-accent-hover --z-accent-pressed --z-accent-muted --z-accent-focus --z-focus --z-focus-glow --z-focus-soft` |
  | `--ok --warn --fail --fail-dark --fail-text --unknown` | `--z-ok --z-warn --z-fail --z-fail-dark --z-fail-text --z-unknown` |
  | `--opacity-*` | `--z-opacity-*` |
  | `--pick --pick-ink --band --band-hover` | `--z-pick --z-pick-ink --z-band --z-band-hover` |
  | `--font-mono --font-geo --font-sans`, `--fs-*` | `--z-font-mono --z-font-geo --z-font-sans`, `--z-fs-*` |
  | `--dur-*`, `--ease-std`, `--glow-in --glow-out --hover-t`, `@property --g --bdc` | `--z-dur-*`, `--z-ease`, `--z-glow-in --z-glow-out --z-hover`, `@property --z-glow --z-ring-color` |

  `space.css` define a escala das restrições globais, `--z-inset` e `--z-container-max: 1280px`.
- Produz: `lint(css: string): { rule: string, selector: string, detail: string }[]`, com duas regras:
  - `prefix`: todo seletor de classe começa com `z-` (ignora números como `.5`).
  - `spacing`: em `src/layout/`, `src/components/` e `src/utilities/`, declarações `padding*`, `margin*`, `gap`, `row-gap`, `column-gap`, `inset*` só aceitam `0`, `auto`, `var(--z-…)` ou `calc()` feito de `var(--z-…)`.

- [ ] **Passo 1: testes que falham** (`test/lint.test.mjs`)
  - `prefix acusa .btn e aceita .z-btn e 0.5`: `lint('.btn{} .z-btn{} a{opacity:.5}')` retorna 1 item com `rule: 'prefix'` e `selector: '.btn'`.
  - `spacing acusa padding: 18px em componente`: `lint('.z-x{padding:18px}', { scope: 'components' })` retorna 1 item `spacing`; `padding: var(--z-space-4)` retorna 0.
  - `dist/zui.css passa no lint`: depois de `build()`, `lint(css)` retorna `[]`.
  - `tokens existem`: o CSS gerado contém `--z-fail: #d93526`, `--z-dur-fast: 400ms`, `--z-space-5: 20px`.
- [ ] **Passo 2:** testes falham.
- [ ] **Passo 3:** implementar tokens, base (reset de `box-sizing`, `font-synthesis: none`, corpo com `--z-bg` e `--z-text`, `:focus-visible` com `--z-focus`, barra de rolagem fina lilás, movimento reduzido zera `--z-dur-*`) e `lint.mjs`. Fontes: `fonts.css` com os mesmos `@font-face` de hoje, URLs `fonts/…`.
- [ ] **Passo 4:** testes passam; `node build.mjs` grava `dist/zui.css`, `dist/zui-fonts.css` e `dist/fonts/`.
- [ ] **Passo 5: commit** (se o Hil pedir) — `feat(zui): add tokens, base styles and css lint`.

### Tarefa 3: motor de forma dos cantos

**Arquivos:** criar `tools/shape.mjs`, `src/tokens/shape.css`, `src/shape/shape.css`, `test/shape.test.mjs`; o build injeta a camada gerada.

**Interfaces:**
- Produz, em `tools/shape.mjs`:
  - `cornerFactors(i: 0..4): { lx, ly, dx, dy }`, frações do canto superior esquerdo: linear `lx = i/4`, `ly = 1 - i/4`; diferença para o arco `dx = [0, -.1739, -.2071, -.1327, 0][i]`, `dy = [0, -.1327, -.2071, -.1739, 0][i]`.
  - `points(sizes: {tl,tr,br,bl}: string, offset: string): string[]`, 20 pontos em sentido horário (5 por canto; TR e BL com índice espelhado).
  - `shapeCss(selectors: string[], ringSelectors: string[]): string`, a regra que declara `--z-e`, `--z-e1-{tl,tr,br,bl}`, `--z-e2-*`, `--z-clip`, `--z-clip-fill`, `--z-pts-{tl,tr,br,bl}` nos seletores e `--z-ring-1`, `--z-ring-2` nos de anel. Mesma matemática do gerador em uso hoje (`web/shell/index.html`, bloco "forma dos cantos"): `--z-e = calc(var(--z-corner) * var(--z-corner-scale))`; `--z-e1-c = max(0px, calc(var(--z-e) - 1px * (0.586 + 0.414 * var(--z-k-c))))`; `--z-e2-c` igual com 2px.
- Produz o contrato dos componentes: o componente declara `--z-corner: <tamanho>` e usa `clip-path: var(--z-clip | --z-clip-fill | --z-ring-1 | --z-ring-2)`. Para entrar no gerador, o arquivo CSS do componente traz os marcadores `/* @shape: <seletores> */` e, se tiver anel, `/* @ring: <seletores> */`. O build coleta todos os marcadores de `src/` e chama `shapeCss`.
- `src/tokens/shape.css`: `@property --z-k-tl|tr|br|bl` (`<number>`, herda, inicial 0) e `--z-corner-scale` (inicial 1); valores por `html[data-z-shape]` (`semi`: tl 0, tr 1, br 0, bl 1; `round`: todos 1; `square`: escala 0); transição de `--z-dur-fast` com `--z-ease` nos cinco no `:root`.
- `src/shape/shape.css`: `.z-shape { clip-path: var(--z-clip); }` com `/* @shape: .z-shape */`, e `.z-shape--fixed` (fatores 0 e escala 1, para quando a forma não deve mudar).

- [ ] **Passo 1: testes que falham** (`test/shape.test.mjs`)
  - `ponto do meio do canto redondo cai no arco`: com `cornerFactors(2)`, `lx + dx` ≈ `0.2929` e `ly + dy` ≈ `0.2929` (tolerância 1e-3).
  - `points devolve 20 pontos e o primeiro do TL está em (0, tamanho)`: `points(...)[0]` contém `calc(0px + var(--z-e) * (0))` e começa a coordenada y com o tamanho cheio.
  - `shapeCss inclui os seletores marcados`: `shapeCss(['.z-shape'], [])` contém `.z-shape {` e `--z-clip: polygon(`.
  - `build coleta marcadores`: com um arquivo de teste em `src/components/` contendo `/* @shape: .z-demo */`, o CSS gerado tem `.z-demo` dentro de `@layer zui.shape`.
- [ ] **Passo 2:** testes falham.
- [ ] **Passo 3:** implementar `shape.mjs`, a coleta de marcadores no `build.mjs` e os dois CSS.
- [ ] **Passo 4:** testes passam; `lint` continua `[]`.
- [ ] **Passo 5: commit** (se o Hil pedir) — `feat(zui): add corner shape engine`.

### Tarefa 4: grid e composição

**Arquivos:** criar `src/layout/container.css`, `grid.css`, `stack.css`, `cluster.css`, `src/utilities/gap.css`; testes no `build.test.mjs`.

**Interfaces:**
- `.z-container`: `max-width: var(--z-container-max)`, `margin-inline: auto`, `padding-inline: var(--z-space-4)`.
- `.z-grid`: `display: grid`, `grid-template-columns: repeat(12, minmax(0, 1fr))`, `gap: var(--z-gap, var(--z-space-5))`. Filhos sem classe de coluna: `grid-column: 1 / -1`.
- `.z-col-{1..12}`: `grid-column: span N`. `.z-col-{sm,md,lg}-{1..12}` nos breakpoints das restrições globais.
- `.z-grid--auto`: `grid-template-columns: repeat(auto-fill, minmax(min(var(--z-grid-min, 250px), 100%), 1fr))`; filhos voltam a `grid-column: auto`.
- `.z-stack`: flex em coluna, `gap: var(--z-gap, var(--z-space-4))`. `.z-cluster`: flex que quebra linha, `align-items: center`, `gap: var(--z-gap, var(--z-space-3))`.
- `.z-gap-{1,2,3,4,5,6,8,10,12}`: `--z-gap: var(--z-space-N)` (camada `utilities`, então vence o padrão do layout).

- [ ] **Passo 1: testes que falham** (`build.test.mjs`)
  - `grid tem 12 colunas e spans 1 a 12`: o CSS contém `repeat(12, minmax(0, 1fr))` e as classes `.z-col-1` a `.z-col-12`, `.z-col-md-6`, `.z-col-lg-4`.
  - `breakpoints corretos`: contém `@media (min-width: 640px)`, `960px` e `1280px`.
  - `gap só por token`: `lint(css)` continua `[]`.
- [ ] **Passo 2:** testes falham.
- [ ] **Passo 3:** implementar os arquivos.
- [ ] **Passo 4:** testes passam.
- [ ] **Passo 5: verificação no navegador** (página da Tarefa 6, ou um HTML temporário em `docs/`):
  - a 1280px, três `z-col-md-4` ficam lado a lado;
  - a 375px, eles empilham, `document.documentElement.scrollWidth <= 375` e um filho sem classe ocupa a linha toda.
- [ ] **Passo 6: commit** (se o Hil pedir) — `feat(zui): add container, 12-column grid, stack and cluster`.

### Tarefa 5: JS — registro e troca de forma

**Arquivos:** criar `src/js/zui.js`, `src/js/shape-switch.js`, `test/registry.test.mjs`; o build copia `src/js/*.js` para `dist/` (`zui.js` na raiz, os demais em `dist/components/`).

**Interfaces:**
- `zui.js` exporta:
  - `register(name: string, mod: { init(el: Element): void, destroy?(el: Element): void }): void`
  - `init(root: ParentNode = document): number`: liga cada `[data-z~="name"]` registrado ainda não ligado e devolve quantos ligou. Guarda os ligados num `WeakSet`.
  - `destroy(root: ParentNode = document): void`
  - Ao carregar no navegador, importa `./components/shape-switch.js`, registra e chama `init()` no `DOMContentLoaded`. Fora do navegador (sem `document`), não faz nada sozinho.
- `shape-switch.js` exporta `{ init, destroy }`. Marcação: um container `data-z="shape-switch"` com botões `data-z-shape-value="chamfer|semi|round|square"` e `aria-pressed`. O clique define `document.documentElement.dataset.zShape` (remove o atributo para `chamfer`) e atualiza `aria-pressed`. Com `data-z-shape-persist` no container, grava e lê `localStorage['zui-shape']` dentro de `try/catch`.

- [ ] **Passo 1: testes que falham** (`test/registry.test.mjs`, com um root falso: objeto com `querySelectorAll(sel)` que devolve elementos falsos com `dataset`)
  - `init liga cada elemento uma vez`: dois `init(root)` seguidos chamam o `init` do módulo uma vez por elemento; o segundo devolve 0.
  - `init ignora nomes não registrados`: `data-z="nada"` não lança erro e devolve 0.
  - `data-z com dois nomes liga os dois módulos`.
- [ ] **Passo 2:** testes falham.
- [ ] **Passo 3:** implementar.
- [ ] **Passo 4:** testes passam.
- [ ] **Passo 5: verificação no navegador:** clicar em "round" na docs; com a transição pausada aos 60ms (`document.documentElement.getAnimations()`), `--z-k-tl` fica entre 0 e 1; ao final, 1.
- [ ] **Passo 6: commit** (se o Hil pedir) — `feat(zui): add module registry and shape switch`.

### Tarefa 6: página de docs da fundação

**Arquivos:** criar `docs/index.html`; atualizar `README.md`; atualizar `.docs/zui.md` (seção "Estado") e o `.todo/README.md`.

**Interfaces:**
- Consome `../dist/zui-fonts.css`, `../dist/zui.css` e `../dist/zui.js`. Nenhum `<style>` com classe própria; layout da página só com `z-container`, `z-grid`, `z-stack`, `z-cluster`.
- Seções: troca de forma (o `shape-switch` com `data-z-shape-persist`), cores (amostras `z-shape` com `--z-corner: 7px` e os tokens), tipografia (escala `--z-fs-*`), espaçamento (barras com a largura de cada `--z-space-*`), grid (12 colunas, responsivo 12/6/4, `z-grid--auto`), forma (caixas `z-shape` com `--z-corner` 4, 8 e 14 px, e uma `z-shape--fixed`).

- [ ] **Passo 1: servir e abrir:** `python -m http.server 8767 --bind 127.0.0.1` em `packages/zui/`, depois abrir `http://127.0.0.1:8767/docs/` no navegador do app.
- [ ] **Passo 2: conferir**
  - console sem erro;
  - as quatro formas mudam as caixas;
  - a 375px, sem rolagem horizontal;
  - com `prefers-reduced-motion: reduce` emulado, a troca de forma é imediata.
- [ ] **Passo 3: camadas:** injetar `<style>:root{--z-accent: red}</style>` (sem camada) e confirmar que `getComputedStyle(document.documentElement).getPropertyValue('--z-accent')` é `red`.
- [ ] **Passo 4: sem JS:** abrir a página com o `<script>` removido. O grid e as amostras aparecem e só a troca de forma deixa de funcionar.
- [ ] **Passo 5:** `node --test packages/zui/test/` com tudo passando e `lint` vazio.
- [ ] **Passo 6: documentar:** na seção "Estado" do `.docs/zui.md`, registrar "fundação pronta" e o que ficou para o plano 11. Marcar esta tarefa no `.todo/README.md`.
- [ ] **Passo 7: commit** (se o Hil pedir) — `docs(zui): add foundation docs page`.
