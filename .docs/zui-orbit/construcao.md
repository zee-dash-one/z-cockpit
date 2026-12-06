---
id: cockpit.zui.orbit.construcao
title: "z-orbit: decisões de construção e pendências"
summary: "Decisões de construção do Claude para o Hil conferir, e o que fica para quem constrói. Leia ao questionar uma escolha da implementação do orbit."
kind: decision
tags: [zui, orbit, decisoes]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-06
---

# z-orbit: decisões de construção e pendências

## Contexto

Respostas às dúvidas da revisão de construção do z-orbit: cada uma é escolha do Claude, não do Hil, para ele conferir. Termina com o que ficou para quem constrói. Leia ao contestar uma escolha da implementação. Anatomia em [anatomia.md](anatomia.md); estado entregue em [../zui/estado-revisao.md](../zui/estado-revisao.md).

## Decisões de construção (do Claude, para o Hil conferir)

Respostas às dúvidas da revisão de construção. Cada uma é uma escolha minha, não do Hil.

1. **Metade esquerda.**
   - As barras começam ancoradas no topo (12h) e descem no sentido anti-horário em direção às 6h, na ordem dos itens da lista.
   - Quando os mínimos e os respiros não cabem na proporção exata, eles vencem: as barras deixam de somar exatamente `L`, e "fecha com 300" é aproximado (a menos do último respiro).
   - Ancorar no topo também cumpre a regra dos 70% sem sorteio.
2. **Regra dos 70%.**
   - Vale por anel inteiro: o do meio, somando as duas metades, e o externo.
   - A colocação é determinística, com variação da semente nas posições e nos respiros, e corte (clamp) para nunca sair da regra; não há "sortear de novo até caber".
   - Na metade direita, as barras inativas se concentram a partir das 12h descendo no sentido horário.
3. **Quantidade de barras decorativas:** de 3 a 7 por metade ou anel, tirada da semente, com ids `decor-0`, `decor-1` e assim por diante.
4. **Mais de 3 ativos.**
   - O anel usa os 3 primeiros da lista; a lista mostra todos.
   - A regra dos três é do produto (`.docs/visoes.md`), não do componente.
   - Com 0 ativos, a lista fica vazia, o miolo mostra "sem foco" e a metade esquerda fica decorativa.
5. **Conectores.**
   - Cruzam por cima das metades direitas dos anéis, como na referência, numa camada acima dos anéis e abaixo do texto.
   - São medidos a partir das posições reais dos itens e refeitos no `ResizeObserver` e ao fim de cada animação.
   - A lista não rola; com itens demais, o componente cresce em altura.
6. **Animação.**
   - Uma barra que troca de metade (um ativo que fica inativo) encolhe onde estava e nasce no novo lugar.
   - Uma atualização que chega no meio de uma animação recomeça a partir do estado interpolado atual.
7. **Medidor da lista:** o `z-meter` ganha uma variante com o número de segmentos configurável (4 na lista). O destaque do item selecionado reaproveita o brilho interno do `z-btn` pressionado.
8. **Ícones.**
   - O zui não tem um conjunto de ícones. O item aceita um `<svg>` na própria marcação.
   - No JSON, `icon` é o nome de um conjunto mínimo que vem com o componente: `box`, `layers`, `server`, `globe`, `db`.
   - Sem ícone, entram as iniciais do nome.
9. **Contrato.**
   - `update()` e `data-z-src` convivem: vale o dado mais recente.
   - `action.href` vira link; sem `href`, vira botão e dispara `z-orbit:action`.
   - A região viva só anuncia a troca de foco, nunca as atualizações de dados.

## O que fica para quem constrói

- A curva exata da distribuição angular, desde que cumpra a regra dos 70% testável.
- O gerador pseudoaleatório (qualquer PRNG pequeno e determinístico, por exemplo mulberry32 sobre um hash de `seed + id`).
- Raios, espessuras e brilho dos anéis, em tokens, guiados pelas imagens de referência.
- Os nomes internos de classes e partes, dentro do padrão `z-orbit__*`.
- A divisão do trabalho em tarefas.
