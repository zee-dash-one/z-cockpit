---
id: cockpit.design.prd
title: "PRD: design system do z-cockpit (índice)"
summary: "Índice do PRD do design system (rascunho): tokens, geometria, 18 componentes, telas, estados, acessibilidade, decisões pendentes e protótipo. Leia para achar o nó certo antes de mexer em UI."
kind: index
tags: [design, prd, mapa]
parent: cockpit.design
status: draft
updated: 2026-12-06
---

# PRD — Design system do z-cockpit

## Contexto

PRD do design system do cockpit: vocabulário único de cor, tipo, forma, componente e estado, para a SPA, o portal e qualquer plataforma. **Rascunho para decisão do Hil (01/12/2026)**, com partes já DECIDIDAS e aplicadas (paleta, tipografia, raios, linguagem visual). Os rótulos VERIFICADO, DECISÃO, PENDÊNCIA e PROPOSTA (definidos em [visão](prd-design-system/visao.md#status-e-rótulos)) dizem quanto cada afirmação vale. Doc dividido em oito nós em `prd-design-system/`; o caminho antigo continua sendo a porta de entrada. Norma atual de interface: [princípios](principios-ui.md).

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [visao.md](prd-design-system/visao.md) | status, rótulos, público, escopo, princípios visuais (seções 1 a 3) | ao começar; para entender rótulos, público, escopo e princípios |
| [fundamentos.md](prd-design-system/fundamentos.md) | cores, estados, tipografia, espaço, raio, linha, brilho (seção 4) | ao escrever CSS, tokens, cores, tipografia ou conferir contraste |
| [geometria.md](prd-design-system/geometria.md) | arcos, regras, layout por largura, linguagem aplicada (seção 5) | ao mexer em layout por largura, contornos ou geometria decorativa |
| [componentes.md](prd-design-system/componentes.md) | contrato de 18 componentes (seção 6) | ao criar ou alterar um componente (leia só o dele) |
| [telas.md](prd-design-system/telas.md) | cinco telas e prioridade de conteúdo (seção 7) | ao decidir o que uma tela mostra e em que ordem |
| [estados-acessibilidade.md](prd-design-system/estados-acessibilidade.md) | estados, acessibilidade, critérios de aceite (seções 8 a 10) | ao tratar erro, atraso, foco, teclado ou revisar critérios |
| [decisoes.md](prd-design-system/decisoes.md) | 8 decisões pendentes (seção 11) | antes de implementar algo marcado como PENDÊNCIA |
| [prototipo.md](prd-design-system/prototipo.md) | casca web/shell, divergências e fontes (seções 12 e 13) | ao comparar com web/shell/index.html e ver divergências; fontes |
