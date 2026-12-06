---
id: cockpit.modelo-dados
title: "Modelo de dados do cockpit"
summary: "Índice do modelo de dados (SQLite): princípio append-only, tabelas, derivação, retenção e backup. Leia ao mexer no schema ou ao procurar o que uma tabela guarda."
kind: index
tags: [modelo-dados, banco, sqlite, mapa]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Modelo de dados

## Contexto

Banco: `/opt/data/z-cockpit/cockpit.db`, SQLite com WAL. DDL em [`../db/schema.sql`](../db/schema.sql). Este arquivo guarda o princípio e o mapa; as tabelas estão nos filhos, agrupadas por assunto.

## Princípio

**Append-only para observação, estado atual derivado.** `checks`, `deploys`, `agent_runs`, `quotas` só crescem. A situação atual é a última linha por chave. Histórico sai de graça e o banco pode ser reconstruído a partir dos eventos.

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [tabelas.md](modelo-dados/tabelas.md) | núcleo, observação append-only, bancos, cofre, ações e histórico | para saber o que cada tabela base guarda |
| [rotinas-alertas.md](modelo-dados/rotinas-alertas.md) | rotinas, portão, eventos, alertas, canais e entregas | ao mexer no agendamento |
| [conhecimento-derivacao.md](modelo-dados/conhecimento-derivacao.md) | tabelas do conhecimento e valores derivados na API | ao ler estado atual ou o índice de docs |
| [retencao.md](modelo-dados/retencao.md) | retenção por dado, tabelas dos coletores, backup | ao mexer em limpeza ou backup |

## Como ler só uma parte

```sh
python3 zk show cockpit.modelo-dados.tabelas --toc
python3 zk show cockpit.modelo-dados.tabelas#núcleo
```
