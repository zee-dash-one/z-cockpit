---
id: cockpit.api.configuracoes
title: "API: escrita de projeto e faixas de aviso"
summary: "Alteração de projeto, layout do Hoje e faixas aviso/perigo dos sinais (`/api/settings/thresholds`). Leia ao mudar limiares ou campos de projeto."
kind: reference
tags: [api, configuracoes, limiares, projetos]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: escrita de projeto e faixas de aviso

> **TL;DR:** Rotas: `PATCH /api/projects/{slug}`, `PUT /api/settings/today_layout`, `GET|PUT|DELETE /api/settings/thresholds`.

## Contexto

Escrita geral com o modo somente leitura (`COCKPIT_READONLY`) e as faixas de aviso e perigo configuráveis pelo usuário. Faz parte da referência da API: índice em [api.md](../api.md).

## Escrita (geral)


Devolvem **403** quando `COCKPIT_READONLY=1` (padrão do código). Em produção hoje estão liberados.

### `PATCH /api/projects/{slug}`

Altera campos de um projeto. Campos aceitos: `next_action`, `next_action_at`, `stage`, `is_active`. Qualquer outro campo gera **422**. Sem campos, gera **400**.

- `is_active: true` tira o projeto do parking lot.
- Resposta: `{ "project": {…}, "warnings": [] }`. Ultrapassar 3 ativos gera aviso, mas não bloqueia.

### `PUT /api/settings/today_layout`

Corpo: `{ "layout": "cards" | "list" | "stage" }`. Qualquer outro valor gera **422**.

### `GET|PUT|DELETE /api/settings/thresholds`

Faixas de aviso e perigo dos sinais (régua única do RAG e da tela Infra). Sinais: `quota` (`warn_pct` 70, `danger_pct` 90), `commit` (`warn_days` 7, `danger_days` 14), `backup` (3 e 7 dias), `cert` (`warn_days_left` 14, `danger_days_left` 7; invertido), `uptime` (`warn_failures` 1, `danger_failures` 3), `deploy` (`warn_days_without` 7), `network` (`latency_warn_ms` 300, `latency_danger_ms` 2500, `warn_failures` 1, `danger_failures` 3, `stale_after_s` 300; ver [infra-rede.md](../infra-rede.md)), `traffic` (`out_warn_mbps`, `out_danger_mbps`: opcionais, ausentes por padrão = sem faixa; Mbps), `database` (`warn_budget_pct` 80, `danger_budget_pct` 100, `wal_warn_mb` 64, `freelist_warn_pct` 25, `quick_check_small_days` 7, `quick_check_large_days` 30, `quick_check_large_mb` 200, `skip_check_above_mb` 2048; o grande precisa ser menor que o limite de pulo) `secrets_rotation` (80 e 100) e `disk` (`warn_pct` 80, `danger_pct` 90; uso do disco em %, 0 a 100, crescente). Todo sinal tem `enabled` (padrão `true`). A mesma régua vale para os alertas: `quota` (alerta `cota.agente`), `disk` (`disco.enchendo`) e `backup` (`backup.atrasado` e `deploy.sem_backup`).

- `GET` (aberto como as leituras): `{effective, defaults, overrides, units}`. Só o que difere do padrão é guardado.
- `PUT` (só o dono humano; agente e outro humano recebem 403, sem sessão 401): corpo parcial com merge sobre os overrides atuais, tudo ou nada. Corpo acima de 16 KB gera 413. Erro de validação gera **422** com `detail: [{field, message}]` em português: número não finito, fora da faixa plausível (pct 0 a 1000, dias 0 a 3650, falhas inteiras de 1 a 100), tipo errado, campo ou sinal desconhecido, unidade trocada (`unit` aceito só se igual à unidade fixa), aviso não antes do perigo (no cert, aviso não maior que o perigo; na rede, `latency_danger_ms` acima de 3000 e `stale_after_s` abaixo de 120).
- `DELETE` (só o dono humano): volta ao padrão de fábrica; sem override é um no-op sem evento.
- Toda mudança grava um evento `note` com quem mudou, o campo, o antes e o depois. Valor salvo corrompido gera aviso no log e cai no padrão de fábrica.
