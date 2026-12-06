---
id: cockpit.web.sininho
title: "App web: sininho de alertas no topo"
summary: "Sininho #bell do header: contagem, cor, painel, atualização própria (60 s), falha de rede e acessibilidade. Leia ao mexer em lib/bell.js ou no cabeçalho."
kind: reference
tags: [web, app, sininho, alertas]
parent: cockpit.web
status: stable
updated: 2026-12-06
---

# App web: sininho de alertas no topo

## Contexto

Item global do cabeçalho (`#bell`, `lib/bell.js`, montado em `app.js`): só leitura de `GET alerts?state=vivos&limit=100`, contagem de abertos críticos e avisos, painel com até 8 alertas e agendador próprio (`REFRESH.bellMs`). Leia ao alterar o sino. Ações de reconhecer e dispensar ficam em [notificacoes.md](notificacoes.md).

## Sininho de alertas no topo

- **Onde:** `#bell` no header, antes do usuário/sair (`lib/bell.js`, montado em `app.js`). Só leitura: faz um único `GET alerts?state=vivos&limit=100` (aberto + reconhecido; dispensados não vêm). Nenhuma rota de escrita; reconhecer e dispensar continuam em `#/notificacoes` (sessão local do hil), e o painel diz isso numa linha quando há alerta aberto.
- **Contagem e cor:** conta só alerta `aberto`, não dispensado, de severidade `critico` ou `aviso` (`info` e `reconhecido` não contam). Cor pela pior severidade aberta (crítico = falha, aviso = atenção); sem alertas, sino neutro sem número; acima de 9 mostra "9+". Calculado no cliente a partir da lista (a API só traz `live_counts` agregado por estado e severidade, sem separar dispensados).
- **Painel (popover):** contagem por severidade e até 8 alertas (críticos primeiro, depois o `last_at` mais recente; inclui reconhecidos), cada um com ícone/cor de severidade (`status-ui.js`), título, resumo curto, "há X min" e estado. Cada item leva a `#/notificacoes?alerta=<id>` (a tela abre aquele alerta); "Ver todas" leva a `#/notificacoes`. Ambos fecham o painel. Vazio: "Nenhum alerta aberto".
- **Atualização:** o agendador das telas é por tela e não serve a um item global; o sininho tem o seu: `REFRESH.bellMs` (60 s), mais uma leitura ao abrir o painel e ao voltar a aba a ficar visível; pausa com a aba oculta; uma requisição por vez. Falha de rede não apaga o último estado bom: o painel mostra "Desatualizado há X" e o sino ganha "(desatualizado)" no rótulo. Sem nenhum estado bom: sino neutro com `title` "indisponível" e nunca um número.
- **Acessibilidade:** `button` com `aria-label` ("Notificações: 2 alertas abertos, crítico"), `aria-expanded`, `aria-controls`; ao abrir o foco vai ao painel; Esc fecha e devolve o foco ao botão; clique fora fecha; Tab percorre os links; a animação só roda sem `prefers-reduced-motion`. Texto da API entra só por `h()` (texto).
