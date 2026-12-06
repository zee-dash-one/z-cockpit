---
id: cockpit.zui.estado-revisao
title: "zui: estado, revisão final do plano 11 e z-orbit (plano 3)"
summary: "Estado em 03/12/2026: revisão final do plano 11 e z-orbit pronto (plano 3): verificado, decisões, diferenças e pendências. Leia ao mexer no orbit ou retomar o ledger de menores."
kind: reference
tags: [zui, estado, orbit, pendencias]
parent: cockpit.zui
status: stable
updated: 2026-12-06
---

# zui: estado, revisão final do plano 11 e z-orbit (plano 3)

## Contexto

Registro de 03/12/2026: correções da revisão final do plano 11 e entrega do z-orbit (plano 3). Leia ao retomar o ledger de menores adiados ou ao mexer no orbit. Spec do orbit em [../zui-orbit.md](../zui-orbit.md); fundação e componentes em [estado.md](estado.md).

## Correções da revisão final do plano 11

**03/12/2026 — correções da revisão final do plano 11.**

- **Verificado:** `npm test` com 221 testes verdes, build e lint de `dist/zui.css` sem achados. Cada correção nasceu de um teste que falhava antes.
- **Decisões:** um `init` que lança é registrado com `console.error` e não impede os outros `[data-z]` (I1); `pager()` cria o `<ul>` que faltar; `src/base/forced-colors.css` devolve um `outline` real (`Highlight`, com `!important` para vencer o `outline: none` da camada de componentes) em todo foco pintado (I2); o clique no `<label>` de select e multiselect chama `preventDefault()` (I3); a região viva da cópia nasce no `init` (I4); o diálogo só fecha se o `pointerdown` também foi no fundo; a marca ✓ da opção sai do nome acessível (`content` com texto alternativo vazio); `#id` do status de cópia usa `getElementById`/`CSS.escape`; multiselect usa `title` como nome de reserva.
- **Pendente:** I3 e I4 e o contorno em alto contraste não foram conferidos no navegador real (só no DOM de teste e por leitura do CSS); o restante do ledger de menores segue adiado.

## z-orbit pronto (plano 3)

**03/12/2026 — z-orbit pronto (plano 3, [`.todo/12-zui-orbit.md`](../../.todo/12-zui-orbit.md); spec em [`.docs/zui-orbit.md`](../zui-orbit.md)).**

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
