---
id: cockpit.api.coleta
title: "API: coleta, sincronização e regras do RAG"
summary: "Pedido de coleta (`/api/sync`), estado da fila (`/api/collect/status`) e resumo das regras do RAG. Leia ao pedir coleta ou interpretar sinal."
kind: reference
tags: [api, coleta, sync, rag]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: coleta, sincronização e regras do RAG

> **TL;DR:** Rotas: `POST /api/sync` (202), `GET /api/collect/status`.

## Contexto

Os coletores rodam fora da API; a API só pede e mostra. Inclui o resumo das regras de sinal (completas em [visoes.md](../visoes.md)). Faz parte da referência da API: índice em [api.md](../api.md).

## Coleta

Os coletores rodam fora da API (`python -m server.collect`, pelo `z-cockpit-collect.timer`). A API só pede e mostra.

### `POST /api/sync` (escrita)

Corpo opcional: `{ "collector": "all" | "git" | "http" | "tls" | "docker" | "todo" | "adr" | "quotas" | "backups" | "notificacoes" | "infra" | "knowledge" | "rede" | "trafego" | "vault" | "ninerouter" }` (padrão `all`). **Só grava uma linha em `collect_requests`; não executa nada.** Responde **202** com `{ "id", "collector", "state": "requested", "deduped" }`. Se já existe um pedido igual em `requested`, devolve o id dele com `deduped: true` (a tela não enche a fila). Nome fora da lista ou campo extra geram **422**. Exige qualquer principal autenticado. O timer reivindica o pedido (`requested`, `running`, depois `done` ou `failed` com o erro) no próximo ciclo; pedido `running` há mais de 15 min é marcado `failed`.

### `GET /api/collect/status`

```json
{ "sampled_at": "…", "pending_requests": 1, "oldest_pending_age_s": 42,
  "collectors": [ { "name": "git", "state": "ok", "interval_s": 300, "age_s": 61,
                    "last_ok_at": "…", "last_run_at": "…", "items": 18, "error": null } ] }
```

`state`: `ok` (última execução ok dentro de 3x o intervalo), `stale` (sem execução ok há mais de 3x o intervalo; `age_s` mostra a idade), `failed` (a última execução falhou ou o recurso está `unavailable`; `error` diz por quê) e `unknown` (nunca rodou). Só `ok` vale como dado; os demais viram `unknown` no RAG e nunca aparecem como verde. Em execução ok, `error` carrega os avisos (por exemplo URL recusada).

### Regras do RAG (resumo; completas em [visoes.md](../visoes.md))

- Uptime: vermelho só com 3 falhas seguidas em um link de produção; 1 ou 2 falhas, amarelo.
- Commit: verde <7 dias, amarelo 7 a 14, vermelho >14. Certificado: >14 verde, 7 a 14 amarelo, <7 vermelho. Backup (serviço com o nome do projeto): <3 dias verde, 3 a 7 amarelo, >7 vermelho. Cota: <70% verde, 70 a 90% amarelo, >90% vermelho; a cota é do servidor e entra na Operação dos projetos ativos.
- Sinal sem dado é `unknown`: não piora o RAG para vermelho, aparece em `rag_detail.reason` ("sem dado: ...") e Operação sem nenhum sinal conhecido é `unknown`, não verde.
- Próxima ação definida: verde; vazia em projeto ativo: vermelho; vazia nos demais: amarelo.
