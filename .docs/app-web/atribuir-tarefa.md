---
id: cockpit.web.atribuir-tarefa
title: "App web: atribuir tarefa"
summary: "Menu e modal de atribuição de tarefa (assigned_to) com pedido de execução opcional; lib/assign-ui.js e task-templates.js. Leia ao mexer em atribuir ou despachar tarefa."
kind: reference
tags: [web, app, tarefas, atribuir]
parent: cockpit.web
status: stable
updated: 2026-12-18
---

# App web: atribuir tarefa

## Contexto

Atribuir responsável a uma tarefa pelo menu "Mais" (Tarefas, Portfólio, Agentes) e, opcionalmente, pedir a execução no mesmo modal; nunca aprova. Código em `lib/assign-ui.js` e `lib/task-templates.js`. Leia ao alterar o modal ou o vínculo com jobs. Endpoints em [endpoints.md](endpoints.md).

## Atribuir tarefa

O menu só **grava o responsável** (`assigned_to`). O modal pode, por opção, também pedir a execução (abaixo); nunca aprova. Código em `lib/assign-ui.js` e `lib/task-templates.js`.

- **Menu inline** (`agentMenu`): `<details class="app-menu">` com os agentes (executáveis + ativos de `GET /api/agents`, sem duplicar), o último escolhido primeiro (`sessionStorage` `cockpit.assign.last`), "Ninguém" no fim. Clique fora fecha; clicar no acionador de outro menu fecha o anterior e abre o novo no mesmo clique; Esc fecha o nível ativo e devolve o foco (`lib/menu-dismiss.js`). Um clique faz `PATCH tasks/{id}` com `{ assigned_to }` (ou `null`), sem confirmação. Fica em Tarefas (coluna "Responsável" e menu "Mais") e no detalhe do agente (tarefas com `assigned_to=<agente>`).
- **Modal curto** (`assignDialog`): no cartão e no resumo do projeto (Portfólio) e no cartão do agente (Agentes). Tarefa aberta existente (`PATCH`) ou nova a partir de modelo de texto (`POST tasks` com `assigned_to`). Os modelos são texto de tarefa (dado), nunca payload de job.
- **Pedir execução (só no modal)**: caixa "Também pedir execução agora (vai para a fila de aprovação)", **desmarcada** por padrão; aparece só quando o agente escolhido é executável (`claude, codex, gemini, opencode, agy`). Marcada, mostra o seletor "Peso" (leve = `light`, pesado = `heavy`). Depois de gravar a tarefa, `POST tasks/{id}/dispatch` com `{ agent, tier }` e nada mais. Sucesso: aviso "Pedido enviado. Aprove em Agentes › Fila." com link `#/agentes/fila`; o job nasce `requested` ("aguarda aprovação") e só a fila aprova, com o diálogo existente. Erro: alerta com a mensagem do servidor, dizendo que a atribuição já gravada continua. Não há botão "executar" fora do modal.
- Sem sessão, a escrita cai no login com `?next=` (comportamento da `api()`).
