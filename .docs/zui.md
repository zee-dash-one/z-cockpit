---
id: cockpit.zui
title: "zui: framework de interface"
summary: "Índice do zui, framework de interface genérico (CSS e JS sem build) extraído do design system do cockpit: desenho, decisões, estado e z-orbit. Leia ao mexer em componente ou token."
kind: index
tags: [zui, design-system, mapa]
parent: cockpit
status: stable
updated: 2026-12-06
---

# zui: framework de interface

## Contexto

Desenho aprovado em 02/12/2026. Fonte: a página Design system de `web/shell/index.html`.

Transforma o design system do cockpit num framework **genérico** (qualquer projeto web que gere HTML e CSS importa com uma linha), com um componente por uso, nomes semânticos (`z-panel__head`), escala de espaçamento, grid e forma de canto trocável. O cockpit é o primeiro cliente. Código em `packages/zui/` ([README](../packages/zui/README.md)).

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [desenho.md](zui/desenho.md) | intenção, metas, antiobjetivos, restrições, abordagens | antes de mudar o rumo |
| [decisoes.md](zui/decisoes.md) | nome, BEM, camadas, tokens, grid, formas, famílias, ordem de trabalho | ao criar ou renomear componente |
| [estado.md](zui/estado.md) | fundação e componentes (planos 1 e 2): verificado, decisões, pendências | antes de mexer em componente entregue |
| [estado-revisao.md](zui/estado-revisao.md) | revisão final do plano 11 e z-orbit (plano 3) | ao retomar menores adiados |
| [zui-orbit.md](zui-orbit.md) | spec do z-orbit, herói do Hoje | ao mexer no orbit |

Planos: [`.todo/10-zui-fundacao.md`](../.todo/10-zui-fundacao.md), [`.todo/11-zui-componentes.md`](../.todo/11-zui-componentes.md), [`.todo/12-zui-orbit.md`](../.todo/12-zui-orbit.md).
