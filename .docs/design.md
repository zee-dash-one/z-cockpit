---
id: cockpit.design
title: "Design e interface do cockpit (índice)"
summary: "Índice da área de design: norma de UI, plano da UI v2, PRD do design system, casca visual, gráficos e modularização. Leia para achar o doc certo antes de mexer em interface."
kind: index
tags: [design, interface, ui, mapa]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Design e interface do cockpit

## Contexto

Área de **design e interface** do cockpit: norma de UI, plano da UI v2, PRD do design system, casca visual, gráficos e modularização de componentes. Escolha de estrutura: `design.md` continua no mesmo caminho e passou a ser o índice da área (`cockpit.design`); o texto antigo dele (a casca) foi movido, sem reescrita, para [design/casca.md](design/casca.md). Os demais docs mantêm o caminho antigo: os grandes viram índice mais filhos em pasta com o mesmo nome. Comece pela norma ([princípios](principios-ui.md)); o framework genérico fica em [zui.md](zui.md) e as telas da SPA em [app-web.md](app-web.md).

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [principios-ui.md](principios-ui.md) | norma v2 do front: dez princípios, regras complementares, contrato do componente de status, inventário de chips | ao criar ou revisar qualquer tela (vale sobre documento antigo) |
| [plano-ui-v2.md](plano-ui-v2.md) | plano de 04/12/2026: aplicação por tela, atribuição de tarefas, OpenCode, z-vault, senha, ondas e decisões | ao entender a ordem e o porquê da UI v2 |
| [prd-design-system.md](prd-design-system.md) | PRD do design system (rascunho): tokens, geometria, componentes, telas, estados, acessibilidade, pendências | ao definir tokens, componentes ou critérios de aceite |
| [design/casca.md](design/casca.md) | casca visual construída (`web/shell`): regiões, navegação, cores, regras desta fase | ao mexer na casca estática |
| [padroes-graficos.md](padroes-graficos.md) | padrão espelhado de gráficos de série temporal (vigente) | ao desenhar ou alterar um gráfico |
| [componentes.md](componentes.md) | modularização e reuso: princípios, componentes do ecossistema, contrato mínimo, quando extrair | ao criar ou extrair um componente (zvault, znotify, sqlitehealth...) |
