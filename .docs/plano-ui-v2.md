---
id: cockpit.design.plano
title: "Plano UI v2 (índice)"
summary: "Índice do plano de 04/12/2026: princípios em todas as telas, atribuir tarefas, OpenCode, z-vault, senha, ondas e decisões. Leia para achar a frente certa e a ordem de execução."
kind: index
tags: [design, plano, ui, mapa]
parent: cockpit.design
status: stable
updated: 2026-12-06
---

# Plano UI v2: princípios em todas as telas, atribuir tarefas, OpenCode, z-vault e senha

## Contexto

Plano de 04/12/2026 para levar os princípios de interface a todas as telas e, junto, atribuir tarefas a agentes, coletar OpenCode, criar o z-vault e tratar a senha do cockpit. Este nó diz **o que** muda, **em que ordem** e **por quê**; a norma de interface é [princípios](principios-ui.md). As tarefas executoras ficam em `.todo/16` a `.todo/38`. Texto datado: confira o estado atual no código e nos docs de área antes de agir. Dividido em cinco nós em `plano-ui-v2/`.

## Origem

Data: 04/12/2026. Autor: planejador (Opus), a pedido do Hil ("sem parar até terminar; as decisões ficam por sua conta"). Execução delegada pela orquestradora a agentes Haiku/Sonnet/Opus, tarefa por tarefa, a partir dos arquivos `.todo/16-*` a `.todo/38-*`.

Norma de interface: [principios-ui.md](principios-ui.md). Este arquivo diz **o que** muda, **em que ordem** e **por quê**.

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [telas.md](plano-ui-v2/telas.md) | visão, verificação de 04/12 e aplicação por tela (seções 1 a 3) | ao aplicar os princípios a uma tela |
| [tarefas-quotas.md](plano-ui-v2/tarefas-quotas.md) | atribuir tarefas (3a/3b) e OpenCode em Quotas (seções 4 e 5) | ao mexer em atribuição, despacho ou coletor OpenCode |
| [zvault.md](plano-ui-v2/zvault.md) | premissas, ameaça e fase 1 do z-vault (seção 6) | para o porquê do cofre; estado atual em cofre.md |
| [execucao.md](plano-ui-v2/execucao.md) | senha, ondas, donos de arquivo e riscos (seções 7 a 9) | ao auditar a ordem de execução ou os riscos |
| [decisoes.md](plano-ui-v2/decisoes.md) | decisões tomadas, decisões do Hil, pendências (seções 10 a 12) | antes de reabrir uma decisão do plano |
