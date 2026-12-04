# zui: framework de interface

Desenho aprovado em 02/12/2026. Fonte: a página Design system de `web/shell/index.html`.

## Intenção

Transformar o design system do cockpit num framework **genérico**, que qualquer projeto web que gere HTML e CSS possa importar. O cockpit vira o primeiro cliente, não o dono. A identidade visual continua a mesma (terminal moderno, chanfros, lavanda, bordas de 1px em degradê, mono). O que muda é a organização:

- **Um componente por uso.** O que parece botão é botão; o que parece painel é painel; o que parece lista é lista. Acabam as variantes paralelas que fazem a mesma coisa com marcação própria.
- **Nomes semânticos.** A classe diz o que a coisa é (`z-panel__head`), não uma abreviação (`lcap`, `tn`, `crw`).
- **Espaçamento padronizado** por escala de tokens, sem valor solto.
- **Grid**, que hoje não existe.
- **Arquivos separados:** CSS, JS, componentes e documentação, em vez de um HTML de 320 KB.

## Metas

1. Importar com uma linha de CSS e, se quiser comportamento, uma de JS. Sem build no projeto que consome.
2. Mesma aparência da página Design system atual, nas quatro formas de canto, salvo as normalizações descritas aqui.
3. Todo componente documentado numa página viva que consome o próprio `dist/`.
4. Acessível (WCAG AA): contraste, foco visível, ARIA correto, teclado, movimento reduzido.
5. Trocar tema de forma dos cantos com um atributo no `<html>`, como hoje.

## Fora do escopo (agora)

- Tema claro.
- Web Components e wrappers por framework (Svelte, React).
- Publicação em npm e repositório próprio (vem quando houver o segundo projeto, regra do `.docs/componentes.md`).
- Migrar a SPA em Svelte (`web/src/`); ela adota o zui depois.
- Navegadores antigos.

## Antiobjetivos (falha mesmo que funcione)

- Exigir build, Node ou bundler de quem importa.
- Componente que não renderiza sem JS. O JS só melhora; sem ele o HTML continua legível e usável.
- Coisa específica do cockpit dentro do zui (cards do Hoje, lista de projetos, agentes). Isso fica no CSS do app, montado com peças do zui.
- Regressão visual não intencional.
- CSS do zui que só se vence com `!important`.

## Restrições

- Navegadores atuais (Chrome, Edge, Firefox, Safari recentes): `@layer`, `@property`, `:has()`, `clip-path`, nesting nativo.
- Zero dependência em runtime. O script de build do próprio zui é Node puro, sem pacote.
- Código, nomes de classe e comentários do zui em inglês (regra do `AGENTS.md`); documentação em português.
- Nenhum segredo, chamada de rede ou estado global além do que o componente precisa.

## Abordagens consideradas

| Abordagem | Troca | Decisão |
| --- | --- | --- |
| **A. CSS nativo + JS de melhoria progressiva** | Importa com `<link>` e `<script type="module">` em qualquer stack; reaproveita quase tudo. Exige seguir a marcação documentada. | **Escolhida pelo Hil.** |
| B. Web Components | Encapsula, mas o shadow DOM prende o CSS (tema e forma dos cantos por fora ficam difíceis) e obriga reescrever quase tudo. | Descartada. |
| C. Sass/PostCSS com build | Mixins, mas o CSS nativo já cobre variáveis, nesting e camadas; cria dependência de ferramenta para editar. | Descartada. |

## Decisões

### Nome e prefixo

- Nome: **zui** (decisão do Hil).
- Prefixo de classe `z-`, de variável `--z-`, de atributo `data-z`. *(Minha proposta.)*

### Convenção de nomes *(minha proposta)*

BEM leve:

- bloco: `z-btn`, `z-panel`, `z-list`
- elemento: `z-panel__head`, `z-panel__body`, `z-list__item`
- modificador: `z-btn--primary`, `z-list--tree`, `z-panel--tone`

**Estado vem de ARIA ou atributo, nunca de classe:** `aria-pressed`, `aria-busy`, `aria-expanded`, `aria-selected`, `aria-current`, `aria-invalid`, `disabled`, `data-state="done|current|todo"`. Estados forçados só para documentação (`is-hover`, `is-focus`) ficam numa camada `zui.docs`, fora do `dist/zui.css`.

### Estrutura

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

### Camadas de CSS

```css
@layer zui.tokens, zui.base, zui.layout, zui.shape, zui.components, zui.utilities;
```

Tudo do zui fica dentro de `zui.*`. O CSS do projeto, fora de camada, sempre ganha.

### Tokens

Renomeados para `--z-*`, mantendo valores:

- cor: estruturais, texto, acento (lavanda), semânticas (`--z-ok`, `--z-warn`, `--z-fail`, `--z-fail-text`, `--z-fail-dark`), gráficos, opacidades, `--z-pick` (tarja), `--z-band`
- tipografia: escala `text.*` (display, h1–h4, body, label, caption, code) e famílias `--z-font-mono|geo|sans`
- movimento: `--z-dur-fast` 400 ms, `--z-dur-med` 800 ms, `--z-dur-slow` 1600 ms, `--z-ease`, `--z-glow-in`, `--z-glow-out`
- forma: `--z-corner` (tamanho do canto do componente) e os fatores por canto

### Espaçamento *(minha proposta)*

Escala de 4 px: `--z-space-1` 4 · `2` 8 · `3` 12 · `4` 16 · `5` 20 · `6` 24 · `8` 32 · `10` 40 · `12` 48.

- Respiro interno de painel e das linhas divisórias: `--z-inset` = `--z-space-5` (20 px). Hoje é 18 px; sobe 2 px para cair na escala.
- Espaço entre cabeçalho de painel e conteúdo: `--z-space-4`.
- Nenhum `padding`, `margin` ou `gap` com número solto nos componentes; só tokens.
- Linhas divisórias: uma cor (`--z-divider`) e sempre com respiro de `--z-inset` dentro de painéis. Tabelas são exceção (linhas de ponta a ponta).

### Grid *(minha proposta)*

- `z-container`: largura máxima e gutter lateral.
- `z-grid`: 12 colunas, `gap` por token (`z-grid--gap-4`). Filhos com `z-col-{1..12}`; por breakpoint `z-col-sm-*`, `z-col-md-*`, `z-col-lg-*`.
- `z-grid--auto`: colunas automáticas por largura mínima (`--z-grid-min`), como o `ds-grid` atual.
- Breakpoints: `sm` 640, `md` 960, `lg` 1280.
- `z-stack` (vertical com gap) e `z-cluster` (linha que quebra, com gap) para composição pequena.

### Forma dos cantos

- `html[data-z-shape="chamfer|semi|round|square"]`, padrão `chamfer`. Substitui `data-forma` (valores em inglês).
- O motor atual (polígonos de 20 pontos, fatores por canto registrados com `@property` e transição rápida) vira `src/shape/`. Componente só declara `--z-corner` e usa `--z-clip`, `--z-clip-fill`, `--z-ring-1` ou `--z-ring-2`.
- Componentes com forma própria (botão `--cut`, setas de etapas) usam as listas de pontos por canto (`--z-pts-tl` etc.).

### Famílias de componentes (unificação)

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

### JS *(minha proposta)*

- `zui.js` (módulo ES) liga sozinho tudo que tem `data-z="..."` ao carregar e expõe `zui.init(root)` para conteúdo inserido depois.
- Um módulo por componente em `components/*.js`, cada um com `init(el)` e `destroy(el)`, importável sozinho.
- Sem dependência, sem estado global além de um `WeakMap` por elemento. Escolha de forma dos cantos lembrada em `localStorage` só se o projeto pedir (`data-z-shape-persist`).

### Documentação

- `packages/zui/docs/index.html` é a página Design system atual, migrada para as classes `z-*` e consumindo `../dist/`.
- Cada componente: exemplo, marcação copiável, estados, ARIA e teclado.
- `.docs/zui.md` (este arquivo) guarda as decisões; o README do pacote, o uso.

### Cockpit como cliente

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

## Estado

**02/12/2026 — fundação pronta (plano 1, [`.todo/10-zui-fundacao.md`](../.todo/10-zui-fundacao.md)).**

- **Verificado:** `packages/zui/` com build em Node puro, tokens `--z-*`, base, fontes, motor de forma (`tools/shape.mjs`, marcadores `@shape`/`@ring`), grid de 12 colunas, `z-stack`, `z-cluster`, `z-gap-N`, registro JS (`data-z`) e troca de forma. 27 testes (`npm test`) e lint sem achados. Na página `packages/zui/docs/`: console limpo, grid lado a lado a 1024px e empilhado a 375px sem rolagem horizontal, troca de forma com valor intermediário aos 60ms, CSS do projeto fora de camada vencendo o zui, página legível sem JS.
- **Decisões tomadas na execução:** tokens de campo (`--ctl-*`), raios (`--r-*`) e classes de papel tipográfico ficam para o plano 11, junto dos componentes que os usam.
- **Pendente:** plano 11 (componentes), 12 (casca do cockpit consome o zui), 13 (comparação visual e publicação). O movimento reduzido foi conferido no CSS gerado, não emulado no navegador.

**02/12/2026 — componentes prontos (plano 2, [`.todo/11-zui-componentes.md`](../.todo/11-zui-componentes.md)).**

- **Verificado:**
  - Componentes: botão e grupo, campos (texto, textarea, select, combobox, múltipla escolha), check, radio, switch, stepper, range, cor, arquivo, painel, lista (com árvore), tabela, abas, paginação, accordion, chip, alerta, progresso, etapas, medidor, gauge, swatch e diálogo, mais os papéis tipográficos. Lista completa e `data-z` em [`packages/zui/README.md`](../packages/zui/README.md).
  - `npm test` com 212 testes verdes, `npm run build` e lint de `dist/zui.css` sem achados. `dist/zui.css` sem nenhuma das classes antigas do shell (`.btn`, `.ctl`, `.tpanel`, `.oct`, `.edge`, `.lcap`, `.tn`, `.pgn`, `.acc`).
  - Navegador, na página `packages/zui/docs/`: console limpo no carregamento e ao percorrer as 11 abas; sem rolagem horizontal da página a 375px em nenhuma aba (a paginação estourava a 472px e passou a quebrar linha); com todos os `<script>` removidos todas as seções ficam visíveis, select, checkbox e `<details>` nativos funcionam, os diálogos de exemplo aparecem por `<dialog open>` e só somem os controles que dependem de JS por desenho (olho da senha, botão de dispensar alerta).
  - Quatro formas, por aba: em `semi`, `round` e `square` o `clip-path` de todo elemento muda com a forma; os únicos fixos são os pedidos pelo desenho (`z-shape--fixed` e a seta do meio de `z-steps--chevrons`).
  - Comparação com o shell (rodada de correção): estilos computados lado a lado (tipografia, tabs, chip, alerta, accordion, paginação, tabela, árvore, opção, botão) e capturas de Campos, Listas, Navegação e Feedback em `chamfer`; Campos também em `semi` e `square`. Achados e corrigidos: dica de campo (11px, `--z-text-2`), texto secundário que usava `--z-text-3` onde o shell usava `--muted` (abas inativas, ícones de campo, stepper, readonly, lacuna da paginação, vazio/resumo da tabela, grupo e meta de opção, vazio do combobox, ícone de ordenar) e anel do alerta em 85% como no shell. Diferenças de 1–2px da escala: alerta 14/22→12/20, cabeçalho de accordion 15→16px, `th` 12,5→13px, paginação 42→44px. A resolução da captura (painel pequeno) não separa cantos de 8px entre formas, então as formas valem pela checagem de `clip-path`; Painéis, Marcação, Escolha, Tipografia (só estilos) e Cores não tiveram captura lado a lado; fica para o plano 13.
  - `test/dom.mjs` agora devolve de `querySelectorAll` um objeto no formato de `NodeList` (sem `map`/`filter`/`find`), como o navegador. Nenhum módulo de `src/js` quebrou com isso (o erro de `alert.js` já estava corrigido); as quebras eram só de testes, que passaram a usar `Array.from`.
- **Decisões tomadas na execução:**
  - Ajustes de escala de 1–2px aceitos: respiro de painel 18→20px; trilho e linha de árvore 30→32px e recuo 18→20px; padding de campo 14→16px e de textarea 7/14→8/16px; botão pequeno 26px (o do shell, não os 28px do desenho); peso do rótulo 500 (Plex Mono só tem 400/500); diálogo com ícone de 76px, canto de 8px, título de 16px e padding 24/32/24/24.
  - Marcas de moldura do painel desenhadas com gradientes sobre tokens, porque o lint proíbe `url()` colorido: ficam levemente diferentes (riscos uniformes) das marcas SVG do shell.
  - Chip e barra de progresso (pílula), gauge (círculo) e segmentos do medidor (quadrado) mantêm forma própria, fora do motor de canto, como no shell.
  - Marcação canônica de campo: `<div class="z-field">` + `<label for>` + `aria-describedby` para dica e erro (o `<label>` envolvendo o campo todo vazava a dica e o botão do olho para o nome acessível). `z-file` mostra o nome do arquivo no input nativo, sem JS. Multiselect usa `z-input z-multiselect`.
  - Paginação mantém o algoritmo do shell (buraco de uma página mostra a página, sem reticências). Tabela ganhou `z-table__scroll` e `z-table__size`, necessários para 375px e para o tamanho de página.
  - O demo de brilho usa `is-hover`/`is-focus` forçados em vez do botão de repetir do shell, que exigiria CSS/JS na página de docs.
- **Pendente (menores adiados, por componente):**
  - Registro e loader: módulo sem `init` fica registrado; falha de carga não é guardada em cache; o teste de falha imprime `console.warn`; `zui-docs.css` sem declaração de ordem de camadas; arquivos velhos em `dist/` não são removidos; `dom.mjs` tem código morto e não reflete `dataset`.
  - Botão: faixa de ocupado escondida em grupo, `--link` e input; `primary` sempre cria contexto de empilhamento; troca extra de ícone ligado/desligado.
  - Campos: `reveal.js` com fallback de pai morto e estado inicial não derivado do `type`; brilho de hover em `readonly`; linha de hover um pouco mais forte que o assentado do shell; largura do anel de foco muda sem transição; textarea repete regras do input.
  - Escolha: Tab no select não confirma a opção ativa; opção vazia sempre vira placeholder; hover e `data-active` realçam em dobro; combobox presume o `span` de envoltório; trocar opções exige `destroy` + `init`; temporizador de reset de formulário não é cancelado no `destroy`; `focusFirstInvalid` pode roubar o foco de um input nativo inválido anterior.
  - Marcação e valores: `range` com marcas sempre ligadas (limite de 12), `stepper` e `range` ficam velhos após reset de formulário, `stepper` conta a partir do valor e não do mínimo, `opacity: .3` fixa, checkbox simples em `z-switch` meio estilizado; `z-file` com legenda dentro do `label` polui o nome, `::-moz-color-swatch` sem recorte e cursor de ponteiro desabilitado; Firefox e Safari não verificados.
  - Painel e lista: `legend` com `* + *` atinge qualquer irmão; `--_corner` herdado vaza para painéis aninhados; ArrowRight em pai expandido com grupo vazio vai para o irmão; recuo da árvore limitado a `aria-level` 8; após `destroy` itens com `aria-expanded="false"` mostram grupos abertos; `z-list--kv` apertada a 375px (pede breakpoint no `src`).
  - Navegação: o `destroy` do `pager()` deixa botões; accordion exclusivo não é reconciliado no carregamento e o contorno de foco pode cortar no chanfro; link com hash para painel de aba escondido; glifos de texto na paginação.
  - Tabela: `isNum` aceita `0x10`/`1e3` e o comparador misto não é transitivo; CSS redundante; testes não cobrem reset do select de tamanho, limite de página e ordenação com filtro; contraste da faixa de linha selecionada não medido; a faixa pode sair do canto chanfrado sem rodapé; gerador da docs só existe no scratchpad.
  - Feedback e diálogo: alerta `fail` sem tinta no título (o `warn` tem); botão de cópia fora de um swatch sem estado visual de "copiado"; região viva em shadow roots; cópia silenciosa em falha com elementos filhos e `'#'+id` sem escape; diálogo alto não rola o anel, prévias duplicam marcação; vírgula faltando na intro de Feedback; `row-reverse` põe "Cancelar" acima de "Salvar" em tela estreita.
  - Geral: testes de string/regex fracos em vários componentes; CRLF em arquivos tocados; repetição de estilos de intro em linha na docs.
  - Plano 12 (casca do cockpit consome o zui) e plano 13 (comparação visual completa nas quatro formas, por aba, e publicação).

**03/12/2026 — correções da revisão final do plano 11.**

- **Verificado:** `npm test` com 221 testes verdes, build e lint de `dist/zui.css` sem achados. Cada correção nasceu de um teste que falhava antes.
- **Decisões:** um `init` que lança é registrado com `console.error` e não impede os outros `[data-z]` (I1); `pager()` cria o `<ul>` que faltar; `src/base/forced-colors.css` devolve um `outline` real (`Highlight`, com `!important` para vencer o `outline: none` da camada de componentes) em todo foco pintado (I2); o clique no `<label>` de select e multiselect chama `preventDefault()` (I3); a região viva da cópia nasce no `init` (I4); o diálogo só fecha se o `pointerdown` também foi no fundo; a marca ✓ da opção sai do nome acessível (`content` com texto alternativo vazio); `#id` do status de cópia usa `getElementById`/`CSS.escape`; multiselect usa `title` como nome de reserva.
- **Pendente:** I3 e I4 e o contorno em alto contraste não foram conferidos no navegador real (só no DOM de teste e por leitura do CSS); o restante do ledger de menores segue adiado.

**03/12/2026 — z-orbit pronto (plano 3, [`.todo/12-zui-orbit.md`](../.todo/12-zui-orbit.md); spec em [`.docs/zui-orbit.md`](zui-orbit.md)).**

- **Verificado:**
  - `npm test` com 318 testes verdes, `npm run build` e lint de `dist/zui.css` sem achados.
  - Na aba "Painel" da página `packages/zui/docs/`: console sem erros; o exemplo lê `docs/orbit-demo.json` (3 ativos, 4 inativos, 6 recursos de infra); clique e seta trocam o foco; "Simular mudança" anima as barras e acrescenta um item ativo; as quatro formas mudam o recorte dos itens e o miolo continua redondo; a 415px o painel empilha sem rolagem horizontal, a 1200px fica lado a lado.
- **Decisões:** a região viva é um elemento oculto à parte (`z-orbit__live`) e só anuncia a troca de seleção; ícone escrito à mão no item é regenerado pelo componente (depois de `destroy` e `init` aparecem as iniciais, salvo `icon` no dado).
- **Verificado (rodada de correção):**
  - Redimensionamento a 1400, 1000 e 1200px: o ponto de convergência fica na borda direita do miolo e cada conector termina no meio da borda esquerda do item (mesmas coordenadas do item, no espaço do viewBox); o conector do título termina na ponta direita da linha. O viewBox acompanha o tamanho do host (1000x480, 958x459 e de novo 1000x480).
  - Sem JavaScript (página com todos os `<script>` removidos): miolo (384x384), cabeçalho, os 3 itens da lista, a ação e o SVG escrito à mão aparecem; o resumo fica visualmente oculto (1x1px). A lista estática traz só os 3 itens do HTML, não os 4 do JSON.
  - Contra a anatomia de `.docs/zui-orbit.md` (itens 1 a 10): título do círculo, nome, estado, grupos e ação (1 a 5) no miolo; ponto de convergência (6) às 3h na borda do miolo; anel do meio com ativos à esquerda e inativos à direita (8 e 9); anel externo com a barra de atenção em amarelo e a crítica em vermelho (10); lista com título e contagem, itens em chevron, selecionado com brilho. Sem diferenças visíveis. Sem imagem de fundo, por não haver imagem neutra.
  - Comparação com o shell antigo (8766): não se aplica, o shell não tem o painel.
- **Diferença conhecida:** o painel do navegador do ambiente de teste não dispara `requestAnimationFrame`; nele, a animação não termina e o observador não redesenha o anel até a próxima atualização. Em navegador normal isso não ocorre; não é defeito do componente, mas o redimensionamento foi medido depois de um `update`.
- **Pendente:**
  - O título da lista mostra `(n/3)`, então com 4 ativos lê "(4/3)", como o plano 12 previu.
  - Movimento reduzido não conferido no navegador.
