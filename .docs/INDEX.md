---
id: cockpit
title: Documentação do z-cockpit
summary: "Mapa (L1) da documentação técnica do cockpit: áreas convertidas, o que cada uma cobre e quando ler; docs ainda sem front matter listados para conversão."
kind: index
tags: [mapa, cockpit]
status: stable
updated: 2026-12-06
---

# Documentação do z-cockpit

## Contexto

Mapa da documentação (nível L1). Cada linha diz o que há e quando ler: desça só no que a tarefa pede, um nível por vez. Antes de abrir qualquer doc, leia o [guia de consumo](conhecimento/consumo.md); para escrever ou converter, o [guia de escrita](conhecimento/escrita.md). Atalho offline: `python3 /data/git/z-one/z-cockpit/zk tree --summary`.

## Áreas

| Nó | Quando ler |
| --- | --- |
| [Conhecimento](conhecimento.md) | ao ler, escrever ou converter docs; CLI `zk`, `_index.json`, rotas `/api/knowledge` |
| [Cofre](cofre.md) | segredos de projeto, `zvault`, reveal, coletor `vault` |
| [Agendamento](agendamento.md) | rotinas, portão de regras, eventos, alertas, canais e entregas |

## A converter (draft, sem front matter)

Ainda no formato antigo: leia com `zk show <arquivo> --toc` e depois `--section`. Ordem humana antiga em [README.md](README.md).

| Documento | Assunto |
| --- | --- |
| [visoes.md](visoes.md) | produto: cinco visões, Hoje, RAG, KPIs |
| [design.md](design.md) | casca visual, regiões, navegação |
| [prd-design-system.md](prd-design-system.md) | PRD do design system (grande: use `--toc`) |
| [principios-ui.md](principios-ui.md) | princípios de interface |
| [padroes-graficos.md](padroes-graficos.md) | padrão de gráficos |
| [app-web.md](app-web.md) | SPA: telas e componentes (grande) |
| [plano-ui-v2.md](plano-ui-v2.md) | plano da UI v2 |
| [zui.md](zui.md) · [zui-orbit.md](zui-orbit.md) | framework zui e painel z-orbit |
| [componentes.md](componentes.md) | modularização e contrato de componente |
| [glossario.md](glossario.md) | termos oficiais |
| [cerebro.md](cerebro.md) | tarefas, concessões, memória, PRDs |
| [arquitetura.md](arquitetura.md) | componentes, fluxos, coletores |
| [modelo-dados.md](modelo-dados.md) | tabelas, derivação, retenção |
| [api.md](api.md) | contrato da API (grande: use `--toc`) |
| [seguranca.md](seguranca.md) | acesso, autenticação, aprovação |
| [bancos.md](bancos.md) | bancos SQLite por projeto |
| [infra-rede.md](infra-rede.md) | rede e InfraPulse |
| [opencode-quotas.md](opencode-quotas.md) | cotas do OpenCode |
| [plano.md](plano.md) | cronograma, fora de escopo, falhas |
