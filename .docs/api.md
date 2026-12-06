---
id: cockpit.api
title: "API do z-cockpit"
summary: "Índice da referência da API HTTP do cockpit (v0.1): autenticação, tarefas, jobs, agentes, rotinas, alertas, infra, conhecimento, cofre e erros. Leia para achar a rota e abrir só o filho certo."
kind: index
tags: [api, mapa, rotas, referencia]
parent: cockpit
status: stable
updated: 2026-12-06
---

# API do z-cockpit

## Contexto

API HTTP do cockpit (`uvicorn server.app:app` em `127.0.0.1:9090`, atrás do nginx em `/cockpit/api/…`), tudo em JSON, datas em UTC ISO 8601. Estado, acesso externo e autenticação estão em [acesso](api/acesso.md). Cada filho traz um TL;DR com as rotas que cobre; os códigos de erro comuns ficam em [erros](api/erros.md). Documentação interativa: `http://127.0.0.1:9090/docs` (OpenAPI do FastAPI).

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [acesso](api/acesso.md) | estado v0.1, acesso externo, login, token, 401/403/429 | antes de qualquer chamada de escrita |
| [projetos](api/projetos.md) | health, today, projetos, layout, mudanças, PRDs | ao ler dados de projeto |
| [tarefas](api/tarefas.md) | CRUD, approve, dispatch | ao criar ou despachar tarefa |
| [agentes](api/agentes.md) | contexto do agente, agentes, concessões, execuções | ao tratar permissão de agente |
| [permissao-execucao](api/permissao-execucao.md) | run-grant e avaliação do despacho | ao mexer em aprovação automática |
| [jobs](api/jobs.md) | criar, ler, aprovar e rejeitar jobs | ao criar ou aprovar job |
| [rotinas](api/rotinas.md) | rotinas, portão de regras, eventos | ao criar ou alterar rotina |
| [alertas](api/alertas.md) | alertas, canais, entregas, regras de aviso | ao mexer em alerta ou canal |
| [coleta](api/coleta.md) | sync, status da coleta, regras do RAG | ao pedir coleta ou ler sinal |
| [configuracoes](api/configuracoes.md) | PATCH de projeto, layout, faixas de aviso | ao mudar limiares |
| [bancos](api/bancos.md) | bancos SQLite monitorados | ao mexer em `/api/databases` |
| [rede](api/rede.md) | rede, alvos, tráfego, Turbo Watcher | ao mexer em `/api/network` |
| [infra](api/infra.md) | infra, CPU ao vivo, resumo, incidentes | ao consumir `/api/infra*`, `/api/events` |
| [conhecimento](api/conhecimento.md) | árvore, busca, docs por seção e gestão (validar, propor, aprovar) | ao ler a base pela API ou montar a tela de edição |
| [cofre](api/cofre.md) | metadados de segredos e reveal | ao mexer em segredos |
| [erros](api/erros.md) | códigos de erro, rotas planejadas | ao interpretar um erro |

## Pedir só uma seção

```sh
python3 zk show cockpit.api.jobs --toc                       # mapa de seções e tokens
python3 zk show cockpit.api.cofre --section "segredos-cofre-zvault-fase-3"
python3 zk find --q "dispatch" --sections                   # acha a seção pela palavra
```

Contratos relacionados: [seguranca.md](seguranca.md), [agendamento.md](agendamento.md), [modelo-dados.md](modelo-dados.md).
