---
id: cockpit
title: Documentação do z-cockpit
summary: "Mapa (L1) da documentação técnica do cockpit: áreas, o que cada uma cobre e quando ler. Desça um nível por vez; nunca carregue a pasta inteira."
kind: index
tags: [mapa, cockpit]
status: stable
updated: 2026-12-06
---

# Documentação do z-cockpit

## Contexto

Mapa da documentação (nível L1): cada linha diz o que há e **quando ler**. Desça só no que a tarefa pede, um nível por vez: área (L2) → documento (L3) → seção (L4). Antes de abrir qualquer doc, leia o [guia de consumo](conhecimento/consumo.md); para escrever ou converter, o [guia de escrita](conhecimento/escrita.md).

Exemplo: tarefa "mudar a tela de Notificações" → `zk show cockpit.web --toc` (índice da área) → `zk show cockpit.web.notificacoes` (só esse nó). Para achar um assunto (a busca olha o corpo também, use no lugar do `grep -r`): `zk find --q "batimento rotina"` → `zk show <id> --toc` → `zk show <id> --section <âncora>`. Comando: `python3 /data/git/z-one/z-cockpit/zk` (veja `--help`).

## Áreas

| Área (id) | Quando ler |
| --- | --- |
| [Conhecimento](conhecimento.md) (`cockpit.conhecimento`) | ao ler, escrever ou converter docs; CLI `zk`, `_index.json`, rotas `/api/knowledge` |
| [Produto](visoes.md) (`cockpit.visoes`) · [cérebro](cerebro.md) · [plano](plano.md) · [glossário](glossario.md) | o que o cockpit é, visões, tarefas e decisões dos agentes, cronograma, termos oficiais |
| [Arquitetura](arquitetura.md) (`cockpit.arquitetura`) · [modelo de dados](modelo-dados.md) · [bancos](bancos.md) · [infra e rede](infra-rede.md) | componentes e fluxos, tabelas e retenção, bancos SQLite por projeto, rede e InfraPulse |
| [API](api.md) (`cockpit.api`) | endpoint, payload ou código de erro (16 filhos por tema: use `--toc`) |
| [Segurança](seguranca.md) (`cockpit.seguranca`) · [cofre](cofre.md) (`cockpit.cofre`) | autenticação, aprovação, allowlist de jobs; segredos, `zvault`, reveal |
| [Automação](agendamento.md) (`cockpit.agendamento`) | rotinas, portão de regras, eventos, alertas, canais e entregas |
| [Interface](design.md) (`cockpit.design`) · [app web](app-web.md) (`cockpit.web`) · [zui](zui.md) (`cockpit.zui`) | casca visual, PRD do design system, plano UI v2; telas e `lib/*`; framework e z-orbit |
| [Cotas do OpenCode](opencode-quotas.md) (`cockpit.opencode-quotas`) | pesquisa e modelo das cotas dos agentes |

## Histórico

[README.md](README.md): ordem humana antiga e estado de 01/12/2026 (substituída por este mapa).
