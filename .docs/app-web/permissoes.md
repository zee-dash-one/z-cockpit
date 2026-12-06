---
id: cockpit.web.permissoes
title: "App web: painel de permissões do agente"
summary: "Painel Permissões na página do agente (#/agentes/agente/<agente>): run-grant-view, leituras e escritas. Leia ao mexer no painel ou no run-grant."
kind: reference
tags: [web, app, agentes, permissoes]
parent: cockpit.web
status: stable
updated: 2026-12-06
---

# App web: painel de permissões do agente

## Contexto

Painel "Permissões" da página de detalhe do agente (tarefa 40, fase 4), em `lib/run-grant-view.js`, ligado a `views/agentes.js`. Leia ao alterar o painel ou o fluxo de run-grant no front. Contrato em `server/api_run_grants.py` e resumo em [../api.md](../api.md); regras de segurança em [../seguranca.md](../seguranca.md).

## Painel de permissões do agente

Painel "Permissões" na página do agente (`#/agentes/agente/<agente>`), em `lib/run-grant-view.js`, ligado em `views/agentes.js` (o loader do agente também busca `GET agents/{agente}/run-grant` e `GET auth/me`). Contrato: `server/api_run_grants.py`, resumo em `api.md`.

- **Estado atual**: "não roda sozinho" (sem permissão, padrão), "permissão sem execução automática", "permissão vencida" ou "roda sozinho" (com os campos em português; "sem nenhum limite" quando é liberdade total). Mostra o uso de hoje (`used_today`, "3 de 5 hoje" ou "sem limite"), quem deu e quando, e o histórico (até 10 linhas). Estilo de `status-ui.js` (`flowState`, ícone+cor), sem chips.
- **Formulário** (sempre os seis campos no `PUT`, `null` = sem limite): "Pode rodar sozinho" (desligado por padrão quando não há permissão); Peso (qualquer, ou os marcados); Repositórios (qualquer, ou lista, um por linha); Limite por dia (sem limite, ou inteiro 1 a 10000); Validade (até revogar, ou data e hora no fuso do navegador, convertida para UTC); "Liberar tarefas sensíveis" (desligado). Cada limite tem a escolha explícita "qualquer / sem limite / até revogar". Liberdade total é permitida.
- **Avisos** (só quando "Pode rodar sozinho" está ligado): `allow_sensitive` ligado e liberdade total (tudo `null`) mostram alerta visível antes de salvar.
- **Validação local** antes do `PUT` (lista vazia, slug inválido, inteiro fora de 1..10000, data ausente ou no passado). O servidor valida de novo; **422** (`detail = [{field, message}]`) aparece embaixo do campo, em português.
- **Revogar** (`DELETE`) pede confirmação (`confirmDialog`, perigo). 404 ("sem permissão vigente") conta como já revogado.
- **401/403**: `PUT`/`DELETE` só valem para o `hil` com sessão `local`. O painel lê `auth/me`: sem sessão, modo `stub` ou conta que não é o dono, o formulário e o botão Revogar ficam desabilitados e um alerta manda reativar a senha do cockpit (`mcmds cockpit-senha`); o estado atual continua visível (o `GET` é aberto). Se o servidor recusar (401/403) depois do carregamento, o mesmo alerta aparece e o formulário é desligado. As chamadas usam `redirectOn401: false` para o aviso aparecer na tela em vez de ir para o login.
- **Guia "Como funciona"**: recolhível, texto estático (`GUIDE`).
- Testes: `test/run-grant-view.test.js` (corpo do `PUT`, validação, avisos, 401/403/422, revogação, painel desabilitado, texto hostil).
