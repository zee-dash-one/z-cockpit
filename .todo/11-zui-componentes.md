# 11 — zui, plano 2: componentes

> **Para agentes:** sub-skill obrigatória: superpowers:subagent-driven-development (escolhida pelo Hil). Passos com checkbox (`- [ ]`).

**Objetivo:** portar os componentes da página Design system de `web/shell/index.html` para `packages/zui/src/components/`, um por uso, com nomes `z-*`, espaçamento só por token, JS de melhoria progressiva e a seção correspondente na página de docs.

**Arquitetura:** cada componente é um arquivo CSS em `src/components/` (camada `zui.components`) e, se tiver comportamento, um módulo em `src/js/` (vai para `dist/components/`). O `zui.js` carrega sob demanda o módulo de cada nome encontrado em `data-z`. A docs (`docs/index.html`) ganha uma seção por família, consumindo `../dist/`.

**Tecnologia:** CSS nativo (`@layer`, `@property`, nesting, `:has()`, `clip-path`), JS ES modules, Node 24 `node:test`, sem dependências.

**Desenho:** [`.docs/zui.md`](../.docs/zui.md) (seções "Convenção de nomes", "Espaçamento", "Forma dos cantos", "Famílias de componentes", "JS"). **Fundação:** [`10-zui-fundacao.md`](10-zui-fundacao.md) — tokens, motor de forma (`--z-corner`, `--z-clip`, `--z-clip-fill`, `--z-ring-1/2`, `--z-pts-*`, marcadores `/* @shape: */` e `/* @ring: */`), grid, registro JS.

**Fonte visual:** `web/shell/index.html`, servida em `http://127.0.0.1:8766/` (menu lateral → Design system). A nova docs fica em `http://127.0.0.1:8767/docs/`. Se os servidores não responderem: `python -m http.server 8766 --bind 127.0.0.1` em `web/shell/` e `… 8767 …` em `packages/zui/`.

## Restrições globais

- Tudo das restrições do plano 10 continua valendo (prefixo `z-`/`--z-`/`data-z`, ordem das camadas, zero dependência, espaçamento só por token, tempos `--z-dur-fast` 400ms / `--z-dur-med` 800ms / `--z-dur-slow` 1600ms com `--z-ease`, forma por `html[data-z-shape]`).
- BEM leve: bloco `z-btn`, elemento `z-panel__head`, modificador `z-btn--primary`. **Estado só por ARIA ou atributo** (`aria-pressed`, `aria-busy`, `aria-expanded`, `aria-selected`, `aria-current`, `aria-invalid`, `disabled`, `data-state`), nunca por classe.
- Um arquivo por bloco: `src/components/<bloco sem z->.css` (ex.: `btn.css` define `.z-btn`, `.z-btn__*`, `.z-btn--*`; `btn-group.css` define `.z-btn-group`).
- Sem cor solta em `components/`, `layout/`, `utilities/`: só `var(--z-…)`, `color-mix()` sobre tokens, `transparent`, `currentColor`. Cor que não existe vira token em `src/tokens/color.css` com o valor exato do shell.
- Respiro de painel e de linha divisória: `--z-inset` (20px; o shell usa 18px — sobe 2px, decisão do desenho). Entre cabeçalho de painel e conteúdo: `--z-space-4`. Linhas divisórias com respiro de `--z-inset`, exceto tabelas.
- Valores de 1–3px que não caem na escala (bordas, deslocamento de anel, `inset: -1px` de pseudo-elemento) não são espaçamento: use `calc(var(--z-space-1) / 4)` ou um token novo `--z-hair: 1px` em `space.css` (criado na Tarefa 1). Nenhuma exceção no lint.
- Sem JS o componente renderiza e é usável; o JS só melhora (teclado, popup próprio, cópia, dispensar).
- O que é do cockpit (Hoje, portfólio, agentes, menu lateral, `.plist`, `.pwrap`) **não** entra no zui.
- Ajuste visual de 1–2 px causado pela escala é permitido e vai para o ledger como `Ruling:`.
- Commit só quando o Hil pedir. Os passos "Commit" são pontos de parada.

## Foco de revisão

1. **Componente sem JS:** cada seção da docs continua legível e operável com o `<script>` removido (select nativo, checkbox nativo, accordion com `<details>`, diálogo aberto por `<dialog open>` na docs). Conferido na Tarefa 13.
2. **As quatro formas de canto em cada componente** (`chamfer`, `semi`, `round`, `square`): nada fica com chanfro fixo, exceto o que o desenho manda (marcador da linha do tempo sempre circular; `z-shape--fixed`). Conferido na verificação de navegador de cada tarefa e na 13.
3. **Teclado e foco visível** em tudo que é interativo (Tab, setas onde o padrão ARIA pede, Esc em popup e diálogo, foco volta ao gatilho). Testes de módulo nas tarefas com JS; conferência no navegador.
4. **Conteúdo inserido depois:** um componente adicionado ao DOM e passado a `zui.init(el)` liga, inclusive quando o módulo ainda não foi carregado. Teste na Tarefa 1.
5. **Movimento reduzido:** nenhuma animação de componente usa duração fixa; todas usam `--z-dur-*`. Teste de build na Tarefa 1 (regra no lint).

---

## Estrutura de arquivos

```
packages/zui/
  src/components/   btn.css btn-group.css field.css input.css textarea.css option.css select.css combobox.css
                    multiselect.css check.css radio.css switch.css stepper.css range.css color.css file.css
                    panel.css list.css table.css tabs.css pagination.css accordion.css chip.css
                    alert.css progress.css steps.css meter.css gauge.css swatch.css dialog.css
  src/utilities/    text.css (papéis tipográficos)
  src/docs/         states.css (camada zui.docs: is-hover, is-focus) -> dist/zui-docs.css
  src/js/           zui.js reveal.js stepper.js range.js select.js combobox.js multiselect.js
                    tree.js tabs.js pagination.js accordion.js table.js alert.js dialog.js copy.js
  test/             components.test.mjs (contrato) + <modulo>.test.mjs por módulo JS
                    test/dom.mjs (DOM falso mínimo, Tarefa 1)
  docs/index.html   uma seção por família
```

## Mapa de origem (shell → zui)

| Família | CSS no shell (linhas) | HTML da docs antiga | JS no shell |
| --- | --- | --- | --- |
| papéis tipográficos | 922–934 | aba Tipografia (2682–2751) | — |
| botão | 280–316, 356–489 | aba Botões (2530–2681), "Botões de formulário" (2514–2529) | `.bw`/`.ibw` 4155–4224, brilho 3715 |
| campo de texto | 490–593 | Texto, Data e hora, Estados, Formulário (2305–2352, 2454–2513) | ícone/olho 3307–3351, data 4225 |
| escolha | 594–636, 654–732 | Escolha e texto longo (2353–2384) | combobox 3409–3545, múltipla 3959–4023, select 4024–4154 |
| marcação e valores | 637–653, 769–816 | Marcação, Valores (2385–2453) | range 3263–3283, stepper 3352–3408 |
| painel | 733–768, 884–921 | molduras em todas as abas | — |
| lista | 1052–1115 | Listas (2877–2888) | árvore 3565–3606 |
| navegação | 1213–1270, 1530–1553 | aba Navegação (3114–3165) | paginação 3727–3795, accordion 3796–3824, abas da docs |
| tabela | 1012–1051 | Tabelas (2889–2965) | 3825–3907 |
| feedback | 817–873, 1116–1212, 957–1011 | aba Feedback (2966–3056), Cores (2752–2874) | gauge 3284, recursos 3703, alertas 3932, paleta 3607–3702 |
| diálogo | 1271–1309 | Diálogos (3057–3113) | 3908–3931 |

As linhas valem para o arquivo de hoje (02/12/2026); se mudarem, procure pelo comentário de cabeçalho citado na tabela.

---

### Tarefa 1: base dos componentes

**Arquivos:** modificar `src/js/zui.js`, `tools/lint.mjs`, `build.mjs`, `src/tokens/space.css`; criar `src/utilities/text.css`, `src/docs/states.css`, `test/components.test.mjs`, `test/dom.mjs`; testes novos em `test/registry.test.mjs`, `test/lint.test.mjs`, `test/build.test.mjs`.

**Interfaces:**
- `zui.js` passa a exportar, além de `register`, `init`, `destroy`:
  - `setLoader(fn: (name: string) => Promise<{init, destroy?}>): void` — padrão no navegador: `name => import(new URL(\`./components/${name}.js\`, import.meta.url))`.
  - `init(root)` continua síncrono e devolve quantos ligou agora; para cada nome em `data-z` sem módulo registrado, chama o loader uma vez por nome, registra o módulo e roda `init(root)` de novo quando ele chega.
  - `ready(): Promise<void>` — resolve quando não há carregamento pendente.
  - Remove o import fixo de `shape-switch` (vira só mais um nome carregado sob demanda).
  - Nome inválido (fora de `/^[a-z][a-z0-9-]*$/`) é ignorado sem chamar o loader.
- `lint(css)` ganha duas regras, nas mesmas camadas de `spacing`:
  - `color`: valores com `#hex`, `rgb(`, `rgba(`, `hsl(`, `hsla(` são achados (inclusive dentro de gradiente).
  - `motion`: `transition`, `transition-duration`, `animation`, `animation-duration` com tempo solto (`\d+m?s`) são achados; `0s`/`0ms` passam.
- `build()` passa a gravar `dist/zui-docs.css` com `src/docs/*.css` dentro de `@layer zui.docs { … }`, fora de `zui.css`.
- `space.css`: `--z-hair: 1px`.
- `text.css`: `.z-text-display`, `-h1`, `-h2`, `-h3`, `-h4`, `-body`, `-reading`, `-label`, `-caption`, `-micro`, `-metric`, `-code` com os valores das linhas 925–936 (fontes e tamanhos pelos tokens `--z-*`; `-code` usa `--z-fs-code` se existir, senão cria o token com 13px); `.z-tone-1`, `-2`, `-3`, `-off`, `-focus` para as cores `.tx-*`.
- Contrato (`test/components.test.mjs`), para cada `src/components/*.css`:
  - usa `var(--z-clip`, `var(--z-clip-fill` ou `var(--z-pts-` ⇒ tem marcador `@shape` que inclui ao menos um seletor do arquivo;
  - usa `var(--z-ring-` ⇒ tem marcador `@ring`;
  - todo bloco (classe sem `__` e sem `--`) definido no arquivo tem o nome do arquivo como prefixo (`btn.css` ⇒ `.z-btn…`);
  - nenhuma classe de estado (`is-*`) fora de `src/docs/`.

- [ ] **Passo 1: testes que falham**
  - `registry`: `init carrega sob demanda o módulo de um nome desconhecido`: com `setLoader` falso que devolve um módulo após um `await`, `init(root)` devolve 0, e após `await ready()` o `init` do módulo foi chamado uma vez para o elemento.
  - `registry`: `o loader é chamado uma vez por nome mesmo com dois elementos e dois init`.
  - `registry`: `nome inválido não chama o loader` (`data-z="../x"`).
  - `lint`: `color acusa #fff, rgba() e gradiente com rgba em componente`; `var(--z-accent)` e `color-mix(in srgb, var(--z-accent) 50%, transparent)` dão 0.
  - `lint`: `motion acusa transition: opacity 200ms`; `transition: opacity var(--z-dur-fast) var(--z-ease)` dá 0.
  - `build`: `zui-docs.css sai à parte, em @layer zui.docs`, e `zui.css` não contém `zui.docs {`.
  - `build`: `papéis tipográficos existem` — contém `.z-text-display` e `.z-text-metric` com `font-variant-numeric: tabular-nums`.
  - `components`: o contrato acima, rodando sobre a pasta (com zero arquivos ele passa); mais um caso com fixture temporária que usa `var(--z-clip)` sem marcador e falha.
- [ ] **Passo 2:** `npm test` → os novos falham pelo motivo esperado.
- [ ] **Passo 3:** implementar. `test/dom.mjs` exporta `el(tag, attrs, children)` e `root(children)` com `querySelectorAll`, `matches`, `closest`, `dataset`, `getAttribute`/`setAttribute`/`removeAttribute`, `addEventListener`/`dispatchEvent` — o mínimo para os testes de módulo das tarefas seguintes (cada tarefa estende se precisar).
- [ ] **Passo 4:** `npm test` verde; `npm run build`; lint de `dist/zui.css` vazio.
- [ ] **Passo 5: navegador:** docs da fundação continua igual, a troca de forma ainda funciona (agora carregada sob demanda), console limpo.
- [ ] **Passo 6: commit** (se o Hil pedir) — `feat(zui): on-demand component loading, color and motion lint, text roles`.

### Tarefa 2: botão

**Arquivos:** `src/components/btn.css`, `btn-group.css`; seção "Botões" na docs.

**Mapa:** `.btn` → `z-btn`; `.btn.primary|ghost|danger|link` → `z-btn--primary|--ghost|--danger|--link`; `.btn.cut` (um canto cortado) → `z-btn--cut`; tamanhos → `z-btn--sm`, `z-btn--lg`; `.btn.icon` → `z-btn--icon`; largura total → `z-btn--block`; grupo segmentado → `z-btn-group`; `aria-pressed`, `aria-busy` (faixa correndo da direita para a esquerda) e `disabled` como hoje.

**Decisão desta tarefa (sem wrapper):** o shell recorta o próprio botão e precisa dos envoltórios `.bw`/`.ibw` criados por JS para o brilho não ser cortado. No zui o `.z-btn` **não** é recortado: `::before` desenha o anel (`clip-path: var(--z-ring-1)`, cor `--z-ring-color`) e o preenchimento fica no próprio fundo recortado por um `::after` com `var(--z-clip-fill)` atrás do conteúdo (`z-index: -1` dentro de `isolation: isolate`); o brilho é `filter: drop-shadow(0 0 calc(var(--z-glow) * 10px) var(--z-focus-glow))` no `.z-btn`, que segue o recorte dos pseudo-elementos. Foco por teclado: anel de 2px (`--z-ring-2`) em vez de `outline`. `<input type="submit|reset|button" class="z-btn">` (sem pseudo-elementos) recebe recorte direto (`clip-path: var(--z-clip)`), borda simulada por `background` em camadas e nenhum brilho — documentado na docs.

- [ ] **Passo 1: testes que falham** (`components.test.mjs`, sobre o `dist/zui.css` gerado)
  - `z-btn tem as variantes e tamanhos`: contém `.z-btn--primary`, `--ghost`, `--danger`, `--link`, `--cut`, `--sm`, `--lg`, `--icon`, `--block`, `.z-btn-group`.
  - `estado por ARIA`: contém `.z-btn[aria-pressed="true"]` e `.z-btn[aria-busy="true"]`; não contém `.z-btn.is-` nem `.z-btn.active`.
  - `z-btn entra no motor de forma e de anel`: `.z-btn` aparece dentro de `@layer zui.shape` nos dois blocos gerados.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar CSS das linhas 280–316 e 356–489 com o mapa e a decisão acima. Tamanhos: `--z-corner` 4px (padrão), alturas de `--ctl-h` 36px → token `--z-control-h: 36px` em `space.css`; `--sm` 28px, `--lg` 44px (conferir no shell e copiar o valor exato).
- [ ] **Passo 4:** `npm test` verde, lint vazio.
- [ ] **Passo 5: docs:** seção "Botões" com variantes, estados (normal, hover e foco forçados via `zui-docs.css` com `is-hover`/`is-focus`, pressionado, carregando, desabilitado), tamanhos, ícone, alternância, grupo e as quatro formas nativas de formulário (`<button type=submit|reset|button>`, `<input type=submit>`). Marcação copiável em `<pre><code>` abaixo de cada exemplo.
- [ ] **Passo 6: navegador:** comparar com a aba Botões do shell nas quatro formas (screenshot de cada), mesmas cores e alturas; brilho do primário segue o chanfro em hover e foco; Tab mostra o anel de 2px; console limpo.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add button and button group`.

### Tarefa 3: campo de texto

**Arquivos:** `src/components/field.css`, `input.css`, `textarea.css`, `src/js/reveal.js`, `test/reveal.test.mjs`; tokens de campo em `src/tokens/color.css`; seção "Campos" na docs.

**Mapa e marcação (sem JS):**
```html
<label class="z-field">
  <span class="z-field__label">Nome</span>
  <span class="z-input"><svg class="z-input__icon" aria-hidden="true">…</svg><input type="text"></span>
  <span class="z-field__hint">Ajuda ou erro</span>
</label>
```
`.field` → `z-field` (+ `__label`, `__hint`, `__error`); `.ctl`/`.cw`/`.affix` → `z-input` (o envoltório é marcação, não JS; o anel, o preenchimento e o brilho ficam nele, como no botão); `<span class="z-textarea"><textarea></textarea></span>` (bloco próprio, mesmo anel e estados do `z-input`); ícone `z-input__icon`; olho da senha: `<button class="z-input__reveal" data-z="reveal" aria-label="Mostrar senha" aria-pressed="false">`. Estados: `:has(input:focus-visible)`, `:has(input[aria-invalid="true"])` (linha `--ctl-line-fail`), `:has(input:disabled)`, `:has(input[readonly])`, `z-field[data-state="ok"]`.
Tokens: `--ctl-fill` → `--z-control-fill`; `--ctl-line`, `-hover`, `-hot`, `-fail`, `-ok`, `-flat` → `--z-control-line`, `-line-hover`, `-line-hot`, `-line-fail`, `-line-ok`, `-line-flat`; `--ctl-bg`, `--ctl-bd` → `--z-control-bg`, `--z-control-border`. Valores exatos das linhas 91–105 (são `rgba`, permitidos só em `tokens/`).

- [ ] **Passo 1: testes que falham**
  - `components`: `.z-textarea:has(` presente para foco e `aria-invalid`.
  - `reveal`: `clicar alterna o type do input irmão e aria-pressed` (password ⇄ text; `aria-label` vira "Ocultar senha"); `destroy remove o listener`.
  - `components`: `.z-input:has(` presente para foco, `aria-invalid` e `disabled`; `--z-control-line-fail` definido em tokens.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar 490–593 e o JS 3307–3351 (só o olho; o ícone passa a ser marcação). Data e hora: só o tema do seletor nativo (`color-scheme`, ícone do calendário), sem JS.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** Texto (text, email, url, tel, search, password com olho, com ícone), Data e hora, Estados (normal, hover/foco forçados, inválido com mensagem, ok, desabilitado, somente leitura), textarea.
- [ ] **Passo 6: navegador:** comparar com as seções do shell nas quatro formas; brilho de foco fora do recorte; olho funciona por clique e teclado; sem JS o olho some e o campo funciona.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add field and text input`.

### Tarefa 4: escolha (opção, select, combobox, seleção múltipla)

**Arquivos:** `src/components/option.css`, `select.css`, `combobox.css`, `multiselect.css`; `src/js/select.js`, `combobox.js`, `multiselect.js` e testes; seção "Escolha" na docs.

**Mapa:** `.lopt`, `.sopt`, `.mopt`, `.combo-opt` → **um** `z-option` (tarja `--z-pick`/`--z-pick-ink` no ativo, `--z-band` no selecionado, `aria-selected`); `.combo-panel` e painéis do select → `z-select__panel` / `z-combobox__panel` (usam `z-panel` da Tarefa 6 depois; nesta tarefa, estilo próprio mínimo com `--z-clip` e anel, migrado na Tarefa 6 se ficar duplicado — ledger).
Marcação sem JS: `<span class="z-input z-select"><select data-z="select">…</select></span>`, `<span class="z-input z-combobox"><input data-z="combobox" list="id"></span><datalist id="id">`, `<span class="z-multiselect"><select multiple data-z="multiselect">`. Sem JS, os nativos funcionam com o tema.
JS: padrões ARIA 1.2 — select-only combobox (select), combobox com lista e autocompletar (combobox), listbox múltipla (multiselect). O elemento nativo continua no DOM, oculto, e recebe o valor (formulário envia igual).

- [ ] **Passo 1: testes que falham** (com `test/dom.mjs`)
  - `select`: `ArrowDown abre e move o ativo; Enter escolhe, fecha e atualiza o <select> nativo e dispara change`; `Esc fecha e devolve o foco ao gatilho`.
  - `combobox`: `digitar filtra as opções pelo prefixo, sem diferenciar maiúsculas e acentos`; `aria-activedescendant aponta para a opção ativa`.
  - `multiselect`: `Espaço alterna a opção ativa e o option nativo fica selected`.
  - `destroy` de cada um restaura o nativo visível.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar CSS 594–636, 654–732 e JS 3409–3545, 3959–4154 para os três módulos (`init(el)`/`destroy(el)`, sem estado global além de `WeakMap`).
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** select, combobox com meta (`data-meta`), seleção múltipla, o textarea já está na Tarefa 3.
- [ ] **Passo 6: navegador:** teclado completo em cada um; clique fora fecha; quatro formas; sem JS os nativos aparecem.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add option, select, combobox and multiselect`.

### Tarefa 5: marcação e valores

**Arquivos:** `check.css`, `radio.css`, `switch.css`, `stepper.css`, `range.css`, `color.css`, `file.css`; `src/js/stepper.js`, `range.js` e testes; seção "Marcação e valores" na docs.

**Mapa:** `.chk` → `z-check` (`<label class="z-check"><input type="checkbox"> Texto</label>`), `.rad` → `z-radio` (mesma marcação com `type="radio"`); `.sw` → `z-switch` (`<input type="checkbox" role="switch">`); stepper → `<span class="z-input z-stepper"><input type="number" data-z="stepper"></span>` (JS põe − e +, segurar repete, Shift ×10); range → `<input type="range" class="z-range" data-z="range">` (JS mantém `--z-fill` e as marcas; sem JS o trilho aparece sem preenchimento); cor → `z-color`; arquivo → `z-file` (`<label class="z-file"><input type="file"><span class="z-file__btn">…</span><span class="z-file__name">`).
Estado mostrado por forma e texto, não só cor (regra do shell).

- [ ] **Passo 1: testes que falham**
  - `stepper`: `+ soma step e respeita max; Shift+ArrowUp soma 10×step; o input dispara input e change`.
  - `range`: `init grava --z-fill com a fração (value-min)/(max-min) e atualiza no input`.
  - `components`: `.z-switch` usa `role="switch"` no seletor (`input[role="switch"]`); `.z-check` cobre `:checked`, `:indeterminate`, `:disabled`, `:focus-visible`; `.z-radio` cobre `:checked`, `:disabled`, `:focus-visible`.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar CSS 637–653, 769–816 e JS 3263–3283, 3352–3408.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** caixas (marcada, indeterminada, desabilitada), opções, interruptor, stepper, faixa com marcas, cor, arquivo.
- [ ] **Passo 6: navegador:** comparar nas quatro formas; teclado (Espaço, setas no radio e no range); sem JS tudo funciona nativo.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add check, radio, switch, stepper, range, color and file`.

### Tarefa 6: painel

**Arquivos:** `panel.css`; seção "Painéis" na docs; se a Tarefa 4 deixou painel duplicado no select/combobox, passa a usar `z-panel`.

**Mapa:** `.fset`, `.tpanel`, `.cpanel`, `.ds-form`, `.combo-panel`, moldura → `z-panel` com `z-panel__head` (título + meta à direita; substitui `.lcap`, `legend`), `z-panel__body` (substitui `.lbody`), `z-panel__foot`; `--frame` = moldura dupla com marcas nos cantos (`.dframe`, linhas 884–921, incluindo os `///` e o traço diagonal); `--tone` com `--z-panel-tone: var(--z-ok|warn|fail|accent)` (base para o alerta); `--z-corner` padrão 14px, `z-panel--sm` 8px. `<fieldset class="z-panel">` com `<legend class="z-panel__head">` funciona (respiro no `padding-top`, como no shell 752).
Espaços: `padding` do corpo `--z-inset`; head→body `--z-space-4`; divisórias internas com respiro `--z-inset`.

- [ ] **Passo 1: testes que falham:** `components`: `.z-panel`, `__head`, `__body`, `__foot`, `--frame`, `--tone`, `--sm` existem; `.z-panel` está nos blocos `@shape` e `@ring`; `fieldset.z-panel > legend` tratado.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar 733–768 e 884–921.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** painel simples, com cabeçalho e rodapé, moldura dupla, com tom, fieldset; e a própria docs passa a usar `z-panel` nas seções anteriores onde o shell usava moldura.
- [ ] **Passo 6: navegador:** quatro formas; o primeiro item não cola no cabeçalho (o problema da "marcada" logo abaixo de "Caixas"); divisórias com respiro.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add panel`.

### Tarefa 7: lista

**Arquivos:** `list.css`; `src/js/tree.js` e teste; seção "Listas" na docs.

**Mapa:** `.ls-*` → `z-list` com `--ordered`, `--bullet`, `--compact` (quadrados e divisórias quase invisíveis com respiro), `--actions` (ícone = `<span class="z-btn z-btn--icon" aria-hidden="true">`, sem ação, segue a forma), `--tree` (`.tree/.tn/.chv/.ti/.tm` → `z-list__item`, `__toggle`, `__icon`, `__meta`; `role="tree"`/`treeitem`, `data-z="tree"`), `--timeline` (`.tl`, marcador `z-list__marker` **sempre circular** em qualquer forma, `data-state="done|current|todo"`), `--kv` (`.kv`, pares chave–valor); itens `z-list__item`, `__title`, `__meta`, `__actions`.

- [ ] **Passo 1: testes que falham**
  - `tree`: `ArrowRight abre o item fechado; ArrowLeft fecha ou sobe ao pai; ArrowDown/Up pula itens ocultos; Home/End; Enter seleciona (aria-selected) e só um fica selecionado`; `roving tabindex: só o item focado tem tabindex 0`.
  - `components`: o marcador da timeline não usa `--z-clip` (é `border-radius: 50%`).
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar 1052–1115 e JS 3565–3606.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** as sete variantes, dentro de `z-panel`.
- [ ] **Passo 6: navegador:** quatro formas (timeline continua circular; ícones da lista com ações mudam de forma); teclado da árvore.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add list variants and tree behavior`.

### Tarefa 8: navegação (abas, paginação, accordion)

**Arquivos:** `tabs.css`, `pagination.css`, `accordion.css`; `src/js/tabs.js`, `pagination.js`, `accordion.js` e testes; seção "Navegação" na docs.

**Mapa:** `.tabs` → `z-tabs` (`role="tablist"`, `aria-selected`, painel `hidden`; `data-z="tabs"`); `.pgn` → `z-pagination` (`<nav aria-label>` + `<ul>`; `aria-current="page"`; `z-pagination--sm` para rodapé de tabela); `.acc` → `z-accordion` sobre `<details class="z-panel z-accordion__item"><summary class="z-accordion__head">` (sem JS abre e fecha nativo; `data-z="accordion"` acrescenta setas/Home/End e modo exclusivo com `data-z-exclusive`).
`pagination.js` exporta também `pager(nav, { total, page, onChange }): { set(page), get() }` (a `makePager` do shell, 3729–3795), usado pela tabela na Tarefa 9.

- [ ] **Passo 1: testes que falham**
  - `tabs`: `ArrowRight/Left com volta, Home/End; ativar mostra o painel de aria-controls e esconde os outros`.
  - `pagination`: `com total 8 e página 1 renderiza « ‹ 1 2 3 … 8 › com « e ‹ desabilitados`; `página 5 renderiza 1 … 4 5 6 … 8`; `set(9) prende em 8`; `onChange recebe a página nova`.
  - `accordion`: `ArrowDown move o foco para o próximo summary`; `com data-z-exclusive, abrir um fecha os outros`.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar 1213–1270, 1530–1553 e JS 3727–3824 e o das abas da docs.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** abas (e a própria docs passa a usar `z-tabs` para separar as famílias, como o shell), paginação normal e compacta, accordion.
- [ ] **Passo 6: navegador:** quatro formas; teclado; sem JS: abas mostram todos os painéis em sequência (painéis sem `hidden` no HTML, o JS esconde), accordion nativo.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add tabs, pagination and accordion`.

### Tarefa 9: tabela

**Arquivos:** `table.css`; `src/js/table.js` e teste; seção "Tabelas" na docs.

**Mapa:** `.tbl` → `z-table` (linhas de ponta a ponta, sem respiro — exceção do desenho); `.tbar` → `z-table__bar` (busca, contagem, ações); `.tfoot` → `z-table__foot` com `z-pagination--sm`; `.tpanel` em volta → `z-panel`. Ordenação por `<button>` no `<th>` com `aria-sort`; seleção por `z-check` na primeira coluna, `aria-selected` na linha; números `font-variant-numeric: tabular-nums` alinhados à direita (`z-table__num`). `data-z="table"` liga ordenar, selecionar todos, buscar e paginar (consome `pager` da Tarefa 8).

- [ ] **Passo 1: testes que falham**
  - `table`: `clicar no cabeçalho ordena asc → desc e grava aria-sort`; `ordenação numérica usa data-value quando existir`; `selecionar todos marca as linhas visíveis e fica indeterminado com seleção parcial`; `busca filtra por texto e reinicia na página 1`.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar 1012–1051 e JS 3825–3907.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** tabela simples, com barra, seleção, ordenação e paginação.
- [ ] **Passo 6: navegador:** quatro formas; a 375px a tabela rola dentro do painel, não a página; teclado no cabeçalho.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add table`.

### Tarefa 10: feedback (chip, alerta, progresso, etapas, medidores, amostra)

**Arquivos:** `chip.css`, `alert.css`, `progress.css`, `steps.css`, `meter.css`, `gauge.css`, `swatch.css`; `src/js/alert.js`, `copy.js` e testes; seções "Feedback" e "Cores" na docs.

**Mapa:** `.pill`, `.chip`, `.tag`, `.st` → `z-chip` (`--ok --warn --fail --info`, ponto `z-chip__dot`; estado com símbolo ✓ △ ×, não só cor); `.alert` → `z-alert` sobre `z-panel z-panel--tone` (ícone, título, texto, ações; dispensar com `<button data-z="alert" data-z-dismiss>`; `role="status"` ou `role="alert"` conforme o tom); `progress`, `.pbar` → `z-progress` (marcas de 25% e fim do valor); `.steps`, `.chevs` → `z-steps` e `z-steps--chevrons` (as setas usam `--z-pts-*`); `.rmeter` → `z-meter` (30 segmentos, limites 60% e 85%, estado por palavra, forma e cor); `.gauge` → `z-gauge` (`--z-value` 0–100); `.cs` e amostras → `z-swatch` (botão de copiar `data-z="copy" data-z-copy="#hex"` com retorno "Copiado" em `aria-live`).

- [ ] **Passo 1: testes que falham**
  - `alert`: `dispensar esconde o alerta (hidden) e move o foco para o próximo focável do container`.
  - `copy`: `copia data-z-copy via navigator.clipboard e, sem clipboard, cai no fallback sem lançar`; `anuncia "Copiado" e volta ao texto original`.
  - `components`: `.z-meter` não depende de JS para mostrar os segmentos (gerados por CSS a partir de `--z-value`, ou marcação fixa de 30 `<i>` — escolha e ledger); `.z-steps--chevrons` usa `--z-pts-`.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar 817–873, 957–1011, 1116–1212 e JS 3284–3306, 3607–3714, 3932–3958. A montagem das linhas da paleta (3607–3702) é da docs, não do zui: fica num `<script>` da própria docs ou em HTML estático.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** chips, alertas nos quatro tons, progresso, etapas, setas, medidor de recurso, medidor circular; aba Cores com amostras e cópia.
- [ ] **Passo 6: navegador:** quatro formas (setas e etapas seguem a forma); vermelho crítico `#d93526` legível; leitor de tela: alerta anunciado.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add chip, alert, progress, steps, meters and swatch`.

### Tarefa 11: diálogo

**Arquivos:** `dialog.css`; `src/js/dialog.js` e teste; seção "Diálogos" na docs.

**Mapa:** `dialog.modal`, `.mpanel`, `.m-*` → `<dialog class="z-dialog">` com `z-dialog__icon`, `__title`, `__body`, `__actions` (moldura = mesma do `z-panel`, 14px); backdrop `color-mix(in srgb, var(--z-bg-deep) 75%, transparent)` + `blur(3px)` (opacidade `--z-opacity-scrim`). Gatilho: `<button data-z="dialog" data-z-target="id">`. Fechar: Esc (nativo), botão `data-z-close`, clique no fundo; foco volta ao gatilho. Tons: `z-dialog--danger` para confirmação destrutiva.

- [ ] **Passo 1: testes que falham:** `dialog`: `clicar no gatilho chama showModal do alvo`; `clique no backdrop (alvo é o próprio dialog fora do retângulo do conteúdo) fecha`; `ao fechar, o foco volta ao gatilho`; `data-z-close fecha com returnValue do botão`.
- [ ] **Passo 2:** falham.
- [ ] **Passo 3:** portar 1271–1309 e JS 3908–3931.
- [ ] **Passo 4:** verde, lint vazio.
- [ ] **Passo 5: docs:** informação, confirmação, destrutivo, com formulário (`method="dialog"`).
- [ ] **Passo 6: navegador:** quatro formas; foco preso no diálogo (nativo), Esc, volta do foco.
- [ ] **Passo 7: commit** (se o Hil pedir) — `feat(zui): add dialog`.

### Tarefa 12: tipografia e cores na docs

**Arquivos:** seções "Tipografia" e "Cores" da docs.

- [ ] **Passo 1:** migrar a aba Tipografia do shell (2682–2751: escala, contraste, famílias, regras) para a docs com `z-text-*`, `z-tone-*`, `z-panel`, `z-list--kv` (substitui `.trow`, `.rules`, `.fam`). Nenhum `<style>` com classe própria; layout só com `z-grid`/`z-stack`/`z-cluster`.
- [ ] **Passo 2:** migrar o restante da aba Cores (escala lavanda, comparação em cinza, hierarquia de botões, gráficos, transparências) com `z-swatch`.
- [ ] **Passo 3: navegador:** comparar com o shell; console limpo.
- [ ] **Passo 4: commit** (se o Hil pedir) — `docs(zui): migrate typography and color pages`.

### Tarefa 13: conferência final e estado

**Arquivos:** `.docs/zui.md` (seção "Estado"), `.todo/README.md`, `packages/zui/README.md`.

- [ ] **Passo 1:** `npm test` verde, `npm run build`, lint de `dist/zui.css` vazio; `dist/zui.css` sem nenhuma das classes antigas (`.btn`, `.ctl`, `.tpanel`, `.oct`, `.edge`, `.lcap`, `.tn`, `.pgn`, `.acc`).
- [ ] **Passo 2: navegador, por aba da docs:** nas quatro formas, screenshot da docs nova e da aba equivalente do shell; diferenças anotadas (as de 1–2px da escala, como `Ruling:`; o resto vira correção).
- [ ] **Passo 3: sem JS:** abrir a docs com os `<script>` removidos; tudo legível e operável (Foco de revisão 1).
- [ ] **Passo 4: 375px:** sem rolagem horizontal na página em nenhuma aba.
- [ ] **Passo 5: documentar:** "Estado" do `.docs/zui.md` (componentes prontos, o que ficou para o plano 12), README do pacote com a lista de componentes e `data-z` disponíveis; marcar o item 11 no `.todo/README.md`.
- [ ] **Passo 6: commit** (se o Hil pedir) — `docs(zui): components done`.
