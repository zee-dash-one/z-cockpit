---
id: cockpit.zui.orbit.anatomia
title: "z-orbit: anatomia (miolo, anéis, lista, conectores)"
summary: "Anatomia numerada do z-orbit: miolo, ponto de convergência, anel do meio e externo, distribuição angular, lista e conectores. Leia ao desenhar ou ajustar o SVG."
kind: reference
tags: [zui, orbit, anatomia, svg]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-06
---

# z-orbit: anatomia (miolo, anéis, lista, conectores)

## Contexto

Descrição peça a peça do desenho (itens 1 a 10): miolo, ponto de convergência às 3h, anel do meio (ativos e inativos), anel externo (saúde da infra), distribuição angular, lista à direita e conectores. Leia ao alterar o SVG ou a regra de cor (60% e 90%). Dados em [dados.md](dados.md).

## Anatomia

Numeração do detalhe do círculo.

```
 ┌─ z-orbit ─────────────────────────────────────────────────────────┐
 │        (10) anel externo: infra                                    │
 │      (8) meio-esquerda: ativos   (9) meio-direita: inativos        │
 │           ┌────── (7) miolo ──────┐                                │
 │           │ (1) PROJETO (FOCO)    │       Projetos ativos (3/3)  UZStore
 │           │ (2) UZStore           │  ╱─────────────────────────────── (conector 1)
 │           │ (3) ● Estágio: …      │(6)──┐ ┌[UZStore      op|prog]┐  (conector 2, ativo)
 │           │ (4) Operacional ▮▮▮ % │  ╲  └─┤                       │
 │           │     Progresso   ▮▮▯ % │   ╲   [z-cockpit    op|prog]   (conector inativo)
 │           │ (5) [→ próxima ação]  │    ╲  [Homelab      op|prog]   (conector inativo)
 │           └───────────────────────┘                                │
 └────────────────────────────────────────────────────────────────────┘
```

## Miolo (7)

- Círculo de borda fina na cor inativa (`--z-line`).
- **Imagem de fundo** opcional, cortada no círculo, com uma camada de filtro por cima (gradiente escuro e leve desfoque) para dar leitura ao texto. Sem imagem: fundo liso.
- **Conteúdo, de cima para baixo:**
  - (1) título do círculo ("Projeto (foco)");
  - (2) título do item selecionado;
  - (3) linha de estado: um ponto, um rótulo e um valor ("● Estágio: Em movimento");
  - (4) até 3 grupos, cada um com rótulo, barra segmentada (o `z-meter` atual) e valor em `%` ou `x/y`;
  - (5) ação: um botão, que é o próximo passo sugerido ou a ação em execução. Em execução, o botão fica ocupado (`aria-busy`).
- **Sem item selecionado:** o estado vazio do shell ("sem foco", traços no lugar dos valores).

## Ponto de convergência (6)

Ponto fixo na borda do miolo, às 3 horas (0° da direita). Todos os conectores saem dele.

## Anel do meio (8 e 9)

- Borda semitransparente e fundo transparente, partida verticalmente em duas metades.
- **Esquerda (8): projetos ativos.**
  - Até 3 barras finas sobre o arco, uma por projeto ativo.
  - **Comprimento total:** `L = A × (Σp / 300)^1,3`, onde `A` é o arco útil da metade esquerda (descontados os respiros) e `p` é o progresso de cada projeto (0–100). Com Σ=300 o arco fecha; com Σ=150, ocupa cerca de 41%.
  - Cada barra recebe a sua parte de `L` proporcional a `p`.
  - Há um mínimo visível por barra (`--z-orbit-min`, por exemplo 4°) e um respiro mínimo entre barras (`--z-orbit-gap`, por exemplo 6°), que nunca some, nem com 300.
- **Direita (9): projetos inativos.**
  - As barras são mais finas que as da esquerda e ficam num raio um pouco menor (mais perto do miolo).
  - Uma barra por projeto inativo, de um risco (mínimo visível) até 1/20 do arco da metade direita.
  - **O comprimento é o tempo de inatividade** (decisão do Hil): quanto mais tempo parado, menor a barra. A escala é relativa:
    - o inativo atualizado mais recentemente ganha 1/20;
    - o mais antigo vira um risco;
    - os demais ficam entre os dois, de forma linear pela data da última atualização.
  - Com um só inativo, ou todos com a mesma data, todos ganham 1/20.
  - O espaçamento é irregular, derivado da semente.

## Anel externo (10): saúde da infra

- Borda semitransparente.
- Uma barra por recurso: CPU, memória, cada partição (inclusive a do NAS), rede e internet.
- **O comprimento é o uso** (decisão do Hil: maior é pior). Cada recurso tem uma fatia máxima igual (o arco útil do anel dividido pelo número de recursos, descontados os respiros), e a barra ocupa `valor%` dessa fatia, nunca menos que o mínimo visível.
- **Cor pelo valor** (decisão do Hil): abaixo de 60%, cor normal; de 60% a 89%, atenção (`--z-warn`); a partir de 90%, perigo (`--z-fail`). O estado vem desses limites, não de um campo do JSON.
- O padrão de espaçamento e de distribuição é o mesmo do anel do meio.
- O estado também aparece em texto no resumo acessível, nunca só na cor.

## Distribuição angular (anéis do meio e externo)

- Ângulos medidos no sentido horário a partir das 12 horas.
- **Zona preferida:** tudo, menos o quadrante de baixo à direita. Ou seja, a esquerda e o topo: das 6h, passando pelas 9h e pelas 12h, até as 3h (180° → 90°, no sentido horário através do 0°).
- **Regra testável:** no máximo 30% do comprimento desenhado de cada anel cai no quadrante de baixo à direita (90°–180°, das 3h às 6h).
  - *Revisão de 03/12/2026, durante a construção:* a primeira versão usava o semicírculo das 7h30 às 1h30. Ela é impossível de cumprir, porque os inativos moram na metade direita e só caberiam 3 barras entre 0° e 45°.
  - A leitura "esquerda e topo" é a das palavras do Hil: "até 30% pode chegar na parte inferior e na direita".
- As posições vêm de um gerador pseudoaleatório com semente. A semente é `data-z-seed`, combinada com o `id` de cada barra. Os mesmos dados sempre produzem o mesmo desenho, e uma barra nova não embaralha as outras.

## Lista (direita)

- **Título** com contagem ("Projetos ativos (3/7)": ativos sobre o total de projetos mantidos, ativos e inativos; decisão do Hil em 03/12/2026) e, à direita, o nome do item selecionado. Uma linha horizontal sai do título; é nela que chega o conector 1.
- **Itens** no formato chevron do shell (canto cortado em cima à esquerda e embaixo à direita, seguindo a forma dos cantos). Cada item tem um ícone num quadro à esquerda, o nome, um mini medidor de 4 segmentos e "op x% | prog y%".
- **Item selecionado:** destaque com o brilho interno, igual ao `z-btn` pressionado, e os detalhes.
- **Seleção:**
  - por clique ou teclado (setas, Home e End; um único ponto de tabulação, padrão de grupo de rádio com `aria-checked`);
  - troca o miolo e reencaminha os conectores;
  - dispara o evento `z-orbit:select` com o `id` do item.

## Conectores

- **Conector 1 (ativo):** sai de (6), sobe em diagonal até o início da linha do título e segue por ela.
- **Conector 2 (ativo):** sai de (6) e, com uma dobra, chega ao meio da borda esquerda do item selecionado, onde termina num ponto.
- **Conectores inativos:** um para cada outro item, mais apagados, com o mesmo desenho de dobra.
- O SVG dos conectores cobre o componente inteiro, é recalculado quando o tamanho muda (`ResizeObserver`) e fica fora da acessibilidade (`aria-hidden`).
- Ao trocar a seleção, o conector ativo migra com animação: o antigo apaga e o novo acende.
