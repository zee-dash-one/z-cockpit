---
id: cockpit.infra-rede.estado
title: "Infra: estado e nível (dois eixos)"
summary: "Os eixos `state` e `level` do InfraPulse, quando cada valor vale e a regra única do `pulse_item`. Leia ao interpretar um item amarelo, vermelho ou desconhecido, ou ao mexer em sinais."
kind: reference
tags: [infra, infrapulse, estado, nivel]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-06
---

# Estado e nível (dois eixos)

## Contexto

**TL;DR:** `state` mede a qualidade da observação; `level` mede a saúde pela régua do usuário; `level` nunca é verde quando `state != ok`. Parte do [índice de infra](../infra-rede.md); coletores em [rede](rede.md) e [certificados](certificados.md).

## Estado e nível (dois eixos)

| Eixo | Valores | Diz |
| --- | --- | --- |
| `state` | `ok` · `unknown` · `stale` · `failed` · `na` | a qualidade da **observação** |
| `level` | `green` · `yellow` · `red` · `unknown` | a **saúde**, pela régua do usuário |

| `state` | Quando |
| --- | --- |
| `ok` | observação fresca (coletor ok e medição dentro de `stale_after_s`) |
| `unknown` | nunca observado (coletor nunca rodou, alvo nunca medido, sem linha) |
| `stale` | dado velho: coletor parado (3x o intervalo), medição mais velha que `stale_after_s`, ou relógio voltou (medição "no futuro", além de 120 s; execução de coletor no futuro, além de 1 h) |
| `failed` | o último ciclo do coletor falhou, ou o retrato do Tailscale veio inválido |
| `na` | não se aplica: sem alvo cadastrado (certificados, bancos) ou sinal desligado na régua |

Regra única, no construtor `pulse_item` (`server/api_infra.py`): `level` nunca é `green` quando `state != ok`, e `na` é sempre `unknown`. Uma sonda caída com dado fresco é `state=ok` e `level=red` (a observação é boa, a saúde não). Dado velho com vermelho por baixo não é "melhorado" para verde: só nunca vira verde.
