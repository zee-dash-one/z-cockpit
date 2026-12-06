---
id: cockpit.zui.estado
title: "zui: estado, fundação e componentes (plano 1 e 2)"
summary: "Estado da fundação (plano 1, 02/12) e dos componentes (plano 2, 02/12): verificado, decisões tomadas na execução e pendências por componente. Leia antes de mexer em componente já entregue."
kind: reference
tags: [zui, estado, componentes, pendencias]
parent: cockpit.zui
status: stable
updated: 2026-12-06
---

# zui: estado, fundação e componentes (plano 1 e 2)

## Contexto

Registro do que foi entregue, verificado e deixado pendente nos planos 1 (fundação) e 2 (componentes) do zui, ambos em 02/12/2026. Leia antes de alterar um componente já entregue, para não perder uma decisão de execução nem repetir um menor adiado. Revisão final e z-orbit em [estado-revisao.md](estado-revisao.md).

## Fundação pronta (plano 1)

**02/12/2026 — fundação pronta (plano 1, [`.todo/10-zui-fundacao.md`](../../.todo/10-zui-fundacao.md)).**

- **Verificado:** `packages/zui/` com build em Node puro, tokens `--z-*`, base, fontes, motor de forma (`tools/shape.mjs`, marcadores `@shape`/`@ring`), grid de 12 colunas, `z-stack`, `z-cluster`, `z-gap-N`, registro JS (`data-z`) e troca de forma. 27 testes (`npm test`) e lint sem achados. Na página `packages/zui/docs/`: console limpo, grid lado a lado a 1024px e empilhado a 375px sem rolagem horizontal, troca de forma com valor intermediário aos 60ms, CSS do projeto fora de camada vencendo o zui, página legível sem JS.
- **Decisões tomadas na execução:** tokens de campo (`--ctl-*`), raios (`--r-*`) e classes de papel tipográfico ficam para o plano 11, junto dos componentes que os usam.
- **Pendente:** plano 11 (componentes), 12 (casca do cockpit consome o zui), 13 (comparação visual e publicação). O movimento reduzido foi conferido no CSS gerado, não emulado no navegador.

## Componentes prontos (plano 2)

**02/12/2026 — componentes prontos (plano 2, [`.todo/11-zui-componentes.md`](../../.todo/11-zui-componentes.md)).**

## Componentes (plano 2): verificado

- **Verificado:**
  - Componentes: botão e grupo, campos (texto, textarea, select, combobox, múltipla escolha), check, radio, switch, stepper, range, cor, arquivo, painel, lista (com árvore), tabela, abas, paginação, accordion, chip, alerta, progresso, etapas, medidor, gauge, swatch e diálogo, mais os papéis tipográficos. Lista completa e `data-z` em [`packages/zui/README.md`](../../packages/zui/README.md).
  - `npm test` com 212 testes verdes, `npm run build` e lint de `dist/zui.css` sem achados. `dist/zui.css` sem nenhuma das classes antigas do shell (`.btn`, `.ctl`, `.tpanel`, `.oct`, `.edge`, `.lcap`, `.tn`, `.pgn`, `.acc`).
  - Navegador, na página `packages/zui/docs/`: console limpo no carregamento e ao percorrer as 11 abas; sem rolagem horizontal da página a 375px em nenhuma aba (a paginação estourava a 472px e passou a quebrar linha); com todos os `<script>` removidos todas as seções ficam visíveis, select, checkbox e `<details>` nativos funcionam, os diálogos de exemplo aparecem por `<dialog open>` e só somem os controles que dependem de JS por desenho (olho da senha, botão de dispensar alerta).
  - Quatro formas, por aba: em `semi`, `round` e `square` o `clip-path` de todo elemento muda com a forma; os únicos fixos são os pedidos pelo desenho (`z-shape--fixed` e a seta do meio de `z-steps--chevrons`).
  - Comparação com o shell (rodada de correção): estilos computados lado a lado (tipografia, tabs, chip, alerta, accordion, paginação, tabela, árvore, opção, botão) e capturas de Campos, Listas, Navegação e Feedback em `chamfer`; Campos também em `semi` e `square`. Achados e corrigidos: dica de campo (11px, `--z-text-2`), texto secundário que usava `--z-text-3` onde o shell usava `--muted` (abas inativas, ícones de campo, stepper, readonly, lacuna da paginação, vazio/resumo da tabela, grupo e meta de opção, vazio do combobox, ícone de ordenar) e anel do alerta em 85% como no shell. Diferenças de 1–2px da escala: alerta 14/22→12/20, cabeçalho de accordion 15→16px, `th` 12,5→13px, paginação 42→44px. A resolução da captura (painel pequeno) não separa cantos de 8px entre formas, então as formas valem pela checagem de `clip-path`; Painéis, Marcação, Escolha, Tipografia (só estilos) e Cores não tiveram captura lado a lado; fica para o plano 13.
  - `test/dom.mjs` agora devolve de `querySelectorAll` um objeto no formato de `NodeList` (sem `map`/`filter`/`find`), como o navegador. Nenhum módulo de `src/js` quebrou com isso (o erro de `alert.js` já estava corrigido); as quebras eram só de testes, que passaram a usar `Array.from`.
## Componentes (plano 2): decisões

- **Decisões tomadas na execução:**
  - Ajustes de escala de 1–2px aceitos: respiro de painel 18→20px; trilho e linha de árvore 30→32px e recuo 18→20px; padding de campo 14→16px e de textarea 7/14→8/16px; botão pequeno 26px (o do shell, não os 28px do desenho); peso do rótulo 500 (Plex Mono só tem 400/500); diálogo com ícone de 76px, canto de 8px, título de 16px e padding 24/32/24/24.
  - Marcas de moldura do painel desenhadas com gradientes sobre tokens, porque o lint proíbe `url()` colorido: ficam levemente diferentes (riscos uniformes) das marcas SVG do shell.
  - Chip e barra de progresso (pílula), gauge (círculo) e segmentos do medidor (quadrado) mantêm forma própria, fora do motor de canto, como no shell.
  - Marcação canônica de campo: `<div class="z-field">` + `<label for>` + `aria-describedby` para dica e erro (o `<label>` envolvendo o campo todo vazava a dica e o botão do olho para o nome acessível). `z-file` mostra o nome do arquivo no input nativo, sem JS. Multiselect usa `z-input z-multiselect`.
  - Paginação mantém o algoritmo do shell (buraco de uma página mostra a página, sem reticências). Tabela ganhou `z-table__scroll` e `z-table__size`, necessários para 375px e para o tamanho de página.
  - O demo de brilho usa `is-hover`/`is-focus` forçados em vez do botão de repetir do shell, que exigiria CSS/JS na página de docs.
## Componentes (plano 2): pendências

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
