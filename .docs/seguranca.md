---
id: cockpit.seguranca
title: "Segurança do cockpit"
summary: "Índice da segurança do cockpit: acesso interno, papéis, autenticação, aprovação de jobs, rotinas e alertas, segredos. Leia antes de mexer em acesso, permissão ou execução."
kind: index
tags: [seguranca, mapa, auth, jobs]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Segurança

## Contexto

Premissa: acesso **interno** (LAN e Tailscale), atrás do TLS atual. Isso reduz o risco, mas não autoriza ingenuidade — o cockpit aprova execução de comandos. Este arquivo é o índice; o texto das regras está nos filhos abaixo. Leia o filho do assunto, não todos.

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [base.md](seguranca/base.md) | superfície, usuário e permissões de arquivo, papéis, escrita vinda da UI | para saber quem acessa o quê e o que o serviço expõe |
| [autenticacao.md](seguranca/autenticacao.md) | principal, provedores, CSRF, ação por rota, concessões, CLI de usuários, pendências | ao mexer em login, token ou permissão de rota |
| [execucao.md](seguranca/execucao.md) | aprovação e execução de jobs, permissão por agente, token de produtor, jobs e runner | ao mexer em jobs, runner ou aprovação |
| [rotinas-alertas.md](seguranca/rotinas-alertas.md) | rotinas e portão, alertas, canais, entregas, lacunas fechadas | ao mexer em rotinas, regras ou avisos |
| [segredos.md](seguranca/segredos.md) | 9router, segredos, auditoria, bancos de outros projetos, cofre, o que não fazer | ao lidar com chaves, bancos externos ou exposição |

## Como ler só uma parte

Não carregue os cinco nós. Veja o mapa e peça a seção:

```sh
python3 zk show cockpit.seguranca.autenticacao --toc
python3 zk show cockpit.seguranca.autenticacao#csrf
```
