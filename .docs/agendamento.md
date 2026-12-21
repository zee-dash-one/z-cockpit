---
id: cockpit.agendamento
title: "Rotinas, regras e alertas"
summary: "Índice da automação do cockpit: rotinas, portão de regras, eventos, alertas, canais e entregas. Leia ao mexer em qualquer coisa que rode sem o Hil clicar."
kind: index
tags: [agendamento, rotinas, alertas, mapa]
parent: cockpit
status: stable
updated: 2026-12-21
---

# Rotinas, regras e alertas

## Contexto

Sistema central de automação: um relógio, um portão de regras que o Hil escolhe, eventos e alertas. Está ligado (`z-cockpit-tick` e `z-cockpit-notify`). A tela Rotinas mostra as rotinas cadastradas no servidor.

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [desenho.md](agendamento/desenho.md) | princípios, glossário, fluxo (a pipe), tabelas | antes de qualquer mudança nas rotinas |
| [regras-alertas.md](agendamento/regras-alertas.md) | regras do portão, alertas, severidade, catálogo, rotinas aprovadas | ao criar regra, alerta ou canal |
| [operacao.md](agendamento/operacao.md) | contrato dos agentes, falhas, retenção, telas, recursos, git, segurança, fases | ao operar ou estender |
| [catalogo.md](agendamento/catalogo.md) | consulta por rotina, script ou projeto, caminhos e chamadas | ao localizar automações e lacunas |
| [nucleo.md](agendamento/nucleo.md) | comportamento do relógio, do portão e do despacho | ao mexer em `routines.py`, `gate.py` |
| [motor-alertas.md](agendamento/motor-alertas.md) | alertas, detectores, entregas, cota, disco e deploys | ao mexer em `alerts.py`, `notify.py` |

Contrato das rotas em [api.md](api.md), garantias em [seguranca.md](seguranca.md), tabelas em [modelo-dados.md](modelo-dados.md).

## Pendências e decisões do Hil

- Exportador do OpenRouter: instalado em 09/12/2026 (timer ativo).
- Troca do z-cron (crontab de reset de cotas e `opencode-notify-api`): decidido em 12/12/2026 manter os dois como estão; ver [operacao.md](agendamento/operacao.md).
- Deploys: escrever o script (imprime `z-cockpit-deploy-commit: <sha>`), cadastrar o alvo `deploy` e incluí-lo no runner, cada passo com o "sim".
- Acesso incomum ao cofre: o que é "incomum" e de onde vem a auditoria.
- `so_avisar` depois do Ciente: hoje fica calado; a alternativa é cada disparo reabrir.
