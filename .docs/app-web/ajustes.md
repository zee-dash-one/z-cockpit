---
id: cockpit.web.ajustes
title: "App web: ajustes ao servidor de 06/12/2026"
summary: "Ajustes do front aos commits d48d289 e a54b974: faixa disk, so_avisar, rótulos do catálogo de notificações e meta dos deploys. Leia ao conferir o que mudou em 06/12/2026."
kind: decision
tags: [web, app, ajustes, servidor]
parent: cockpit.web
status: stable
updated: 2026-12-06
---

# App web: ajustes ao servidor de 06/12/2026

## Contexto

Registro dos ajustes do front quando o servidor mudou em 06/12/2026 (commits `d48d289` e `a54b974`): régua `disk` em Configuração, parâmetro `severidade` da regra `so_avisar`, rótulos do catálogo de alertas e metadados dos deploys. Leia ao mexer em [rotinas.md](rotinas.md), [notificacoes.md](notificacoes.md) ou [infra.md](infra.md) para saber por que está assim.

## Ajustes ao servidor

- **Régua de faixas**: o sinal `disk` (`warn_pct`, `danger_pct`, `enabled`, em %) entra em `/cockpit/config/` e na lista de Configuração só com o rótulo; valores, padrões e unidades vêm do `GET /api/settings/thresholds`. Sinal que o servidor não devolve é ignorado em `/cockpit/config/`.
- **Rotinas, regra `so_avisar`**: o parâmetro `severidade` (`info|aviso|critico`, padrão `aviso`) sai do JSON Schema do catálogo como lista (mesmo mecanismo das demais regras; rótulo "Severidade do aviso" e efeito de cada opção em `enumLabel`). A regra antiga `{}` aparece sem parâmetros e, ao salvar, grava `{"severidade": "aviso"}`.
- **Notificações, catálogo**: `kindLabel` usa o título da API, depois `KIND_LABEL` (inclui `rotina.aviso`, `disco.enchendo`, `git.main_a_frente_de_prod`, `deploy.sem_backup`) e, para tipo desconhecido, `humanizeId` (texto curto, nunca o id cru comprido). Detectores têm `detectorLabel`. O texto de "ainda não implementados" sem a API ficou só com o que o servidor ainda lista.
- **Infra, deploys**: cada deploy mostra `env`, `commit_sha` (7 caracteres) e `job_id` quando existirem (`deployMeta`); deploy antigo sem esses campos aparece como antes.
