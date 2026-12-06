---
id: cockpit.design.graficos
title: "Padrões de gráficos"
summary: "Norma dos gráficos do front: o padrão espelhado vigente para séries temporais (entrada acima, saída abaixo, teto 1/2/5, lacuna, acessibilidade). Leia ao desenhar ou alterar um gráfico."
kind: guide
tags: [design, graficos, charts, a11y]
parent: cockpit.design
status: stable
updated: 2026-12-06
---

# Padrões de gráficos

## Contexto

Norma do front (`web/app`). Os novos padrões entram aqui conforme o Hil os definir; até lá vale o único vigente.

| Padrão | Quando usar | Estado |
| --- | --- | --- |
| Espelhado | todo gráfico de série temporal do cockpit (tráfego, CPU, memória, latência...) | vigente |

Hoje vale um padrão só: o **espelhado**, para toda série temporal (entrada acima do zero, saída abaixo, teto 1/2/5, lacuna quebra a linha, texto acessível). Leia ao desenhar ou alterar um gráfico; as regras estão em [Espelhado](#espelhado-vigente) e a geometria compartilhada em [app-web.md](app-web.md).

## Espelhado (vigente)

1. Entrada ou valor positivo **acima** da linha zero, saída ou negativo **abaixo**; série sem sentido (CPU, memória) usa só a metade positiva, de 0 ao teto.
2. Linha fina (~1,4 a 1,5 px, `non-scaling-stroke` no SVG) sobre área translúcida (~0,16 a 0,18). Cores dos tokens do zui (`--z-chart-*`: entrada azul, saída laranja), nunca fixas no código; a forma também distingue (entrada contínua, saída tracejada, marcadores diferentes).
3. Eixo Y legível, com teto 1/2/5×10^n estável: sobe de imediato, desce devagar.
4. Marcador do valor atual e do pico da janela; número atual em fonte grande (KB/s, MB/s).
5. Hover/foco/setas: linha vertical e valores exatos do ponto real mais próximo; a conversão cursor-instante é a mesma do desenho.
6. Lacuna quebra a linha; "sem dado" nunca vira zero.
7. Texto acessível: `role="img"` com `aria-label` curto (valores atuais e pico) e resumo para leitores de tela.
8. Respeitar `prefers-reduced-motion`. Faixas de alerta são do usuário, nunca fixas no código.

Geometria compartilhada: `lib/traffic.js` (`chartModel`, `pathD`, `areaD`, `niceScale`) para SVG; `lib/turbo.js` para o canvas. Ver [app-web.md](app-web.md).
