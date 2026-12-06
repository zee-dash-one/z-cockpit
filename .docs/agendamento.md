---
id: cockpit.agendamento
title: "Rotinas, regras e alertas (arquitetura v2)"
summary: "Índice da automação do cockpit: rotinas, portão de regras, eventos, alertas, canais e entregas. Leia ao mexer em qualquer coisa que rode sem o Hil clicar."
kind: index
tags: [agendamento, rotinas, alertas, mapa]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Rotinas, regras e alertas (arquitetura v2, proposta)

## Contexto

Fase 1 (núcleo) e fase 2 (alertas, canais, entregas, servidor) implementadas em 05/12/2026; lacunas fechadas em 06/12/2026. Nada instalado nem ligado: os timers `z-cockpit-tick` e `z-cockpit-notify` estão versionados e exigem o "sim" do Hil. **Substitui** o desenho de 01/12/2026 (agendamento só para o z-cron). Pedido do Hil (05/12/2026): um sistema central, com regras que ele escolhe, que todos os agentes seguem e que gera notificações como uma pipe; liberdade para reescrever e descartar o que já existe, desde que a arquitetura nova seja limpa e funcional.

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [desenho.md](agendamento/desenho.md) | princípios, glossário, fluxo (a pipe), tabelas | antes de qualquer mudança nas rotinas |
| [regras-alertas.md](agendamento/regras-alertas.md) | regras do portão, alertas, severidade, catálogo, rotinas aprovadas | ao criar regra, alerta ou canal |
| [operacao.md](agendamento/operacao.md) | contrato dos agentes, falhas, retenção, telas, recursos, git, segurança, fases | ao operar ou estender |
| [fase1.md](agendamento/fase1.md) | código e 19 decisões do núcleo | ao mexer em `routines.py`, `gate.py`, despacho |
| [fase2.md](agendamento/fase2.md) | alertas, detectores, entregas e decisões | ao mexer em `alerts.py`, `notify.py` |
| [lacunas.md](agendamento/lacunas.md) | o que fechou em 06/12, pendências do Hil, decisões abertas | antes de propor algo novo |

Contrato das rotas em [api.md](api.md), garantias em [seguranca.md](seguranca.md), tabelas em [modelo-dados.md](modelo-dados.md).
