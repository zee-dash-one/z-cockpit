# zui

Framework de interface com cara de terminal moderno: CSS em camadas e JS opcional, sem dependências. Nasceu do design system do z-cockpit; o desenho e as decisões estão em [`.docs/zui.md`](../../.docs/zui.md).

## Usar

Copie `dist/` para o projeto e importe:

```html
<link rel="stylesheet" href="zui/zui-fonts.css"> <!-- opcional: fontes hospedadas -->
<link rel="stylesheet" href="zui/zui.css">
<script type="module" src="zui/zui.js"></script> <!-- opcional: comportamento -->
```

Tudo do zui fica em `@layer zui.*`, então qualquer CSS do projeto fora de camada ganha sem `!important`.

## Componentes

Cada bloco é um arquivo em `src/components/<nome>.css`; a página `docs/index.html` mostra todos, com marcação copiável.

- **Botões:** `z-btn` (variantes, tamanhos, ícone, ocupado) e `z-btn-group`.
- **Campos:** `z-field`, `z-input`, `z-textarea`, `z-select` e `z-option`, `z-combobox`, `z-multiselect`, `z-check`, `z-radio`, `z-switch`, `z-stepper`, `z-range`, `z-color`, `z-file`.
- **Estrutura:** `z-panel`, `z-list` (inclui árvore e `z-list--kv`), `z-table`.
- **Navegação:** `z-tabs`, `z-pagination`, `z-accordion`.
- **Feedback:** `z-chip`, `z-alert`, `z-progress`, `z-steps`, `z-meter`, `z-gauge`, `z-swatch`.
- **Diálogo:** `z-dialog`.
- **Painel:** `z-orbit` (círculo de foco, três anéis de barras, lista em chevron e conectores; guiado por JSON). Spec em [`.docs/zui-orbit.md`](../../.docs/zui-orbit.md).
- **Tipografia:** papéis `z-text-display`, `-h1` a `-h4`, `-body`, `-reading`, `-label`, `-caption`, `-micro`, `-code`, `-metric` e os tons `z-tone-*`.
- **Layout:** `z-container`, `z-grid`, `z-stack`, `z-cluster`, `z-gap-N`.

Sem JavaScript os componentes aparecem e funcionam com o que o HTML já faz (select, checkbox e `<details>` nativos, `<dialog open>`); o JS só melhora.

## Módulos `data-z`

Um elemento com `data-z="nome"` carrega `components/<nome>.js` sob demanda. `zui.init(el)` liga o que for inserido depois.

| `data-z` | Vai em | O que faz | Atributos |
| --- | --- | --- | --- |
| `shape-switch` | grupo de botões | troca a forma dos cantos | `data-z-shape-value` nos botões, `data-z-shape-persist` |
| `reveal` | botão do campo de senha | mostra e oculta a senha | `aria-pressed` |
| `select` | `<select>` | popup próprio sobre o select nativo | |
| `combobox` | `<input list>` | campo com lista e `<datalist>` | |
| `multiselect` | `<select multiple>` | escolha múltipla | |
| `stepper` | `<input type="number">` | botões de mais e menos | |
| `range` | `<input type="range">` | valor e marcas do slider | |
| `tree` | lista da árvore | navegação por teclado | `aria-expanded`, `aria-level` |
| `tabs` | lista de abas | setas, Home e End | |
| `pagination` | `<nav class="z-pagination">` | monta a lista de páginas | `data-z-total`, `data-z-page` |
| `accordion` | grupo de `<details>` | accordion sobre `<details>` | `data-z-exclusive` |
| `table` | painel da tabela | ordenar, filtrar, selecionar, paginar | `data-z-all`, `data-z-found`, `data-z-selected`, `data-z-bulk`, `data-z-page-size`, `data-z-size-select` |
| `alert` | botão de dispensar do alerta | dispensa o aviso | `data-z-dismiss` |
| `dialog` | botão que abre o `<dialog>` | abre, fecha e devolve o foco | `data-z-target`, `data-z-close` |
| `orbit` | `<div class="z-orbit">` | desenha anéis e conectores a partir do JSON, seleção por clique e setas, anima cada mudança | `data-z-seed`, `data-z-src`, `data-z-refresh` (segundos); eventos `z-orbit:select` e `z-orbit:action`; `update(el, dados)` e `select(el, id)` |
| `copy` | botão de copiar | copia o texto e avisa por região viva | `data-z-copy`, `data-z-copy-status` |

## Forma dos cantos

`<html data-z-shape="semi">` troca a forma de todos os elementos com `.z-shape`: `chamfer` (padrão, sem atributo), `semi`, `round` ou `square`. A troca anima com `--z-dur-fast`.

A animação mora numa `transition` no `:root`. Se o projeto declarar a sua própria `transition` no `:root` ou no `html`, ela substitui a do zui e a troca de forma passa a ser instantânea. Para manter as duas, inclua `--z-k-tl, --z-k-tr, --z-k-br, --z-k-bl, --z-corner-scale` na sua lista.

## Espaçamento

Layouts usam `--z-gap` (padrão `--z-space-5`, 20px), definido pelas classes `.z-gap-N`. Ele não herda: um grid dentro de outro volta ao padrão. No grid de 12 colunas o espaço entre colunas é limitado a `--z-gap-cap` (1/24 da largura), para não estourar a tela estreita.

## Construir

```sh
node build.mjs        # gera dist/
node --test "test/**/*.test.mjs"
```

Não edite `dist/`; edite `src/`.
