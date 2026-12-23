---
id: cockpit.cerebro-tipos-de-tarefa
title: "Tipos de tarefa: simples, complexa e recorrente"
summary: "Três tipos de tarefa: simples, complexa (subtarefas em sequência, uma por vez) e recorrente (ligada a uma rotina cron). Leia ao criar tarefa, dividir trabalho grande ou agendar."
kind: decision
tags: [cerebro, tarefas, subtarefas, recorrentes, rotinas, cron]
parent: cockpit.cerebro
status: stable
updated: 2026-12-23
---

# Tipos de tarefa: simples, complexa e recorrente

## Contexto

Decisão do Hil em 12/12/2026: o cockpit é o lugar único de trabalho e de agendamento. Toda tarefa é de um de três tipos, e a tela **Tarefas** tem uma aba para cada um (`#/tarefas`, `#/tarefas/complexas`, `#/tarefas/recorrentes`). O campo é `tasks.kind`; o padrão é `tarefa`, então tudo que já existia continua simples.

## Os três tipos

| Tipo (`kind`) | O que é | Como termina |
| --- | --- | --- |
| `tarefa` | Trabalho com começo e fim. É o padrão. | Quem a faz marca `feita`. |
| `complexa` | Trabalho grande dividido em **subtarefas feitas em sequência, uma por vez**. A tarefa complexa não é executada: quem executa são as subtarefas. | Sozinha: vira `feita` quando todas as subtarefas estão `feita` (as `descartada` não contam). |
| `recorrente` | Trabalho que se repete. Fica ligada a uma **rotina** (o cron central do servidor) pelo nome. | Nunca termina: a rotina a dispara a cada vez. |

## Subtarefas (tarefa complexa)

- Criar: `POST /api/tasks` com `parent` = código da tarefa complexa. A mãe vira `complexa` na primeira subtarefa.
- Anexar tarefa já existente: `PATCH /api/tasks/{id}` com `parent` = código da mãe. Só tarefa simples, sem subtarefas, do mesmo escopo. O código atual permanece. `depends_on` não muda: a ordem da cadeia continua nas dependências, e ramos paralelos não viram uma fila única. Recusa: mãe `feita` ou `descartada` (409); subtarefa como mãe, tarefa complexa, recorrente ou com filhas (422). Não reparenta: tarefa que já é subtarefa dá 409.
- **Um nível só:** subtarefa não tem subtarefa, e tarefa recorrente não recebe subtarefa.
- **Código e ordem:** no `POST`, o código é `<mãe>.NN` (`S-05.01`, `S-05.02`...) e cada subtarefa nova depende da anterior (`depends_on`), então só começa quando a anterior está `feita`. No `PATCH` de anexo, o código e o `depends_on` atuais ficam. O despacho automático (`despachar_tarefas`) já respeita `depends_on`; o despacho manual de uma subtarefa bloqueada dá 409.
- **A mãe não se despacha:** `POST /api/tasks/{id}/dispatch` numa complexa dá 409 e diz qual é a próxima subtarefa.
- **Estado da mãe, derivado das filhas:** todas feitas = `feita`; alguma `em_andamento` ou `feita` = `em_andamento`; senão `aberta`. Mãe `proposta` ou `descartada` não muda.
- **Leitura:** a tarefa complexa traz `progress` (`total`, `done`, `next`) e `subtasks` (na ordem).
- Mãe já encerrada (`feita` ou `descartada`) não recebe subtarefa nova (409).

## Tarefas recorrentes e rotinas

- Criar: `kind: "recorrente"` e, se a rotina já existe, `routine` = nome dela. Dá para ligar depois: `PATCH` com `routine`; vazio desliga.
- A rotina é o relógio (cron ou intervalo), criada na tela **Rotinas** só pelo Hil. A tarefa só aponta para ela. A leitura traz `routine` (nome, se está ativa e o gatilho).
- O despacho automático **ignora** tarefas complexas e recorrentes; ele pega só tarefas simples (e subtarefas prontas).
- O que falta para a rotina de fato disparar a tarefa recorrente e para scripts fixos entrarem como rotina está na tarefa complexa **Centralizar o cron nas rotinas do cockpit** (S-NN, no cockpit).

## O que um agente faz

- Trabalho grande: propor **uma tarefa complexa com subtarefas**, e não uma tarefa enorme. Proposta de agente continua nascendo como `proposta` e só o Hil aprova.
- Algo que precisa se repetir: propor uma tarefa recorrente e dizer a rotina desejada no texto. Rotina é criada só pelo Hil; o agente não agenda nada sozinho.
- Antes de começar uma subtarefa, conferir se a anterior está `feita`. Se não estiver, não começar.
