---
id: cockpit.web
title: "App web (front conectado à API)"
summary: "Índice do front web/app em ES modules: casca, rotas, libs, telas (Hoje, Infra, Rotinas, Conhecimento, Notificações, sininho, permissões), CRUD, testes. Leia ao mexer em qualquer tela do cockpit."
kind: index
tags: [web, app, front, mapa]
parent: cockpit
status: stable
updated: 2026-12-06
---

# App web (front conectado à API)

## Contexto

Front novo do cockpit, ao lado do protótipo `web/shell/`. Lê a API real e usa o zui para todos os componentes. Publicado em **`/cockpit/app/`**; desde 12/12/2026 a raiz `/cockpit/` responde 301 para `/cockpit/app/` (o `www/index.html` antigo fica só como backup).

O zui é publicado em `/cockpit/zui/` a partir do `dist/` do projeto zui; o app só usa esse caminho publicado.

Cada tela e cada assunto tem o seu nó: leia só o da tela que vai mexer.

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [casca.md](app-web/casca.md) | casca, rotas por hash, comportamento, limites conhecidos | ao mexer em rota ou roteador |
| [libs.md](app-web/libs.md) | `lib/*` e atualização ao vivo | ao mexer em biblioteca ou ritmo de refresh |
| [endpoints.md](app-web/endpoints.md) | tela -> leituras e escritas, mapa do orbit | ao conferir rota de uma tela |
| [infra.md](app-web/infra.md) | Infra & Quotas, InfraPulse, Turbo Watcher | ao mexer em `#/infra` |
| [infra-grafico.md](app-web/infra-grafico.md) | gráfico de tráfego e padrão espelhado | ao mexer em gráfico |
| [conhecimento.md](app-web/conhecimento.md) | tela de Conhecimento: árvore em níveis, busca, leitor, Markdown seguro e gestão dos docs (editor, Salvar) | ao mexer em `#/conhecimento` |
| [fluxo-projeto.md](app-web/fluxo-projeto.md) | fluxo de projeto: Novo projeto, sequência padrão, Executar com OpenCode, Aprovar | ao mexer no Portfólio, em `api_projects`, `scaffold` ou no executor |
| [gestao-agentes.md](app-web/gestao-agentes.md) | desenho (não construído): adicionar e gerenciar agentes por tipos conhecidos | antes de mexer na lista de agentes |
| [rotinas.md](app-web/rotinas.md) | tela de Rotinas | ao mexer em `#/rotinas` |
| [notificacoes.md](app-web/notificacoes.md) | tela de Notificações | ao mexer em alertas, canais, regras |
| [sininho.md](app-web/sininho.md) | sininho do topo | ao mexer em `lib/bell.js` |
| [permissoes.md](app-web/permissoes.md) | painel de permissões do agente | ao mexer em run-grant |
| [atribuir-tarefa.md](app-web/atribuir-tarefa.md) | menu e modal de atribuição | ao mexer em atribuir tarefa |
| [crud.md](app-web/crud.md) | regras de gravação e formulários | ao criar formulário |
| [editor-documento.md](app-web/editor-documento.md) | tela padrão de edição de texto (z-docedit): abas Markdown e Prévia editável | ao criar ou mudar tela que edita texto |
| [testes.md](app-web/testes.md) | testes e publicação | antes de testar ou publicar |

## Exemplo: ler só uma tela

Tarefa: "mudar a coluna X da tela de Rotinas".

```sh
python3 zk show cockpit.web.rotinas --toc
python3 zk show cockpit.web.rotinas --section tela-de-rotinas
python3 zk show cockpit.web.endpoints --section telas-e-endpoints   # só se precisar da rota
```

Norma de interface em [principios-ui.md](principios-ui.md) (plano em [plano-ui-v2.md](plano-ui-v2.md)); gráficos em [padroes-graficos.md](padroes-graficos.md).
