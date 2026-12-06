---
id: cockpit.modelo-dados.retencao
title: "Modelo de dados: retenção, coletores e backup"
summary: "Retenção por tipo de dado, tabelas dos coletores (tarefa 02) e como fazer o backup do banco. Leia ao mexer em limpeza, coletores ou backup."
kind: reference
tags: [modelo-dados, retencao, backup, coletores]
parent: cockpit.modelo-dados
status: stable
updated: 2026-12-06
---

# Modelo de dados: retenção, coletores e backup

## Contexto

Quanto tempo cada dado vive, as tabelas dos coletores e o backup consistente do `cockpit.db`. Coletores em [arquitetura.md](../arquitetura.md#coletores).

## Retenção

| Dado | Retenção |
| --- | --- |
| `checks` | 30 dias (agregação diária depois) |
| `db_stats` | 30 dias detalhado; 1 ano com uma amostra por dia |
| `net_traffic` | 30 dias (1 linha por minuto por interface, ~43 mil linhas por interface); depois apaga |
| `net_samples` | 30 dias detalhado; 1 ano com uma amostra por dia por alvo (e pelo Tailscale) |
| `agent_runs` | 90 dias |
| `events` | permanente |
| `deploys`, `backups`, `quotas` | 1 ano |
| `secret_access` | 1 ano (prod); 180 dias (homol); 90 dias (dev) |
| `jobs` | 90 dias |
| `pipeline_events` | 90 dias (o banco recusa apagar antes; limpeza diária do `server.collect`) |
| `alerts` | até o Hil dispensar; dispensados apagados 90 dias depois (entregas em cascata), pela limpeza diária |
| `routine_runs` | acompanha a rotina (sem limpeza nesta fase) |
| `collect_requests` (`done`/`failed`), `git_state`, `collector_runs` | 30 dias |

Limpeza pelo `server.collect`, uma vez por dia, só com `DELETE ... WHERE ts < corte` (nunca amplo). Hoje aplicada a `checks`, `git_state`, `collector_runs`, `collect_requests`, `pipeline_events` e alertas dispensados (90 dias); `deploys`, `backups` e `quotas` (1 ano) ficam para depois.

### Tabelas dos coletores (tarefa 02)

| Tabela | Conteúdo |
| --- | --- |
| `git_state` | uma linha por projeto e coleta: `last_commit_at`, `dirty`, `ok`, `error` |
| `todo_state` | estado atual por projeto: checkboxes abertos e feitos, arquivos lidos e ignorados |
| `collector_runs` | cada execução de coletor: `ok`, `items`, `error` (ou avisos), `detail` JSON curto; sustenta `stale`/`unknown` |
| `project_links.internal` | 1 = link de rede interna, o coletor http aceita loopback/link-local |

`quotas.provider` é `<agente>:<unidade>` (`codex:tokens`); `window` é `daily`, `weekly`, `monthly` ou, do rate limiter, `1m` e `30m`.
Contas por provedor (coletor `ninerouter`, 06/12/2026): `<provedor>-<conta>:requests` (`openrouter-openrouter_hz:requests`),
`window` `daily`, `used` = requisições do dia UTC, `lim` = limite de `quota_contas` (padrão 1000). Linha com `used` e
`lim` nulos = conta que saiu (inativa): encerra a série e é ignorada por detectores e telas. O retrato de entrada
(`ninerouter-openrouter.json`, em `COCKPIT_HOST_SNAPSHOT_DIR`) não é gravado no banco; só o resultado vira linha de
`quotas` e de `collector_runs` (`detail`: `ativas`, `inativas`; nunca nomes).

## Backup

1. Cópia consistente: `sqlite3 cockpit.db ".backup '${COCKPIT_BACKUP_DIR}/z-cockpit-YYYYMMDD.db'"`
2. Diário, mantendo 7 dias.
3. O próprio cockpit mostra a idade do backup na visão Infra — inclusive o dele.
