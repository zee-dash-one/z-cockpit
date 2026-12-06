---
id: cockpit.zui.orbit
title: "z-orbit: herói do Hoje (desenho)"
summary: "Índice da spec do z-orbit, painel central do Hoje (círculo com anéis, lista em chevron, conectores): desenho, anatomia, dados e decisões. Leia ao mexer no orbit."
kind: index
tags: [zui, orbit, mapa]
parent: cockpit.zui
status: stable
updated: 2026-12-06
---

# z-orbit: herói do Hoje (desenho)

## Contexto

Estado: **aprovado pelo Hil em 03/12/2026**. Plano em [`.todo/12-zui-orbit.md`](../.todo/12-zui-orbit.md).

O z-orbit é o painel central do Hoje: um **círculo** com o item em foco e, em volta, o estado de todos os projetos e da infra, ligado por conectores a uma **lista** em chevron. Nasce para o caso do Hil, mas é componente do zui; outros dashboards usam o **modo básico**. Pai: [zui](zui.md).

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [desenho.md](zui-orbit/desenho.md) | intenção, metas, antimetas, restrições, abordagens | antes de mudar o propósito |
| [anatomia.md](zui-orbit/anatomia.md) | miolo, anéis, distribuição angular, lista, conectores | ao mexer no SVG |
| [dados.md](zui-orbit/dados.md) | JSON, modo básico, animação, a11y, largura mínima | ao alimentar ou animar |
| [construcao.md](zui-orbit/construcao.md) | decisões de construção e pendências | ao contestar uma escolha |
