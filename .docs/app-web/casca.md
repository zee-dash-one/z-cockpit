---
id: cockpit.web.casca
title: "App web: casca, rotas e limites"
summary: "Casca do front (index.html, app.js, views), tabela de rotas por hash, comportamento comum e limites conhecidos. Leia ao mexer no roteador, numa rota nova ou ao checar o que ainda não existe."
kind: reference
tags: [web, app, rotas, casca]
parent: cockpit.web
status: stable
updated: 2026-12-18
---

# App web: casca, rotas e limites

## Contexto

Casca do app web em `web/app/`: `index.html`, `app.css`, `app.js` (roteador por hash e carga de views), uma view por tela e os limites conhecidos. Leia ao criar ou mudar rota, ao tocar o roteamento ou antes de afirmar que algo "falta" no front. Bibliotecas `lib/*` em [libs.md](libs.md); rota a rota com endpoints em [endpoints.md](endpoints.md).

## Estrutura da casca

| Arquivo | Papel |
| --- | --- |
| `index.html` | casca: sidebar com as telas (links funcionam sem JS), topo com sessão, `<main>`, avisos (`#toasts`) e pilha de acompanhamento (`#watch`) |
| `app.css` | só o que é do app (layout, composição), com tokens `--z-*` |
| `app.js` | roteador por hash, carga de views sob demanda, erros, liga o agendador de atualização |
| `views/*.js` | uma view por tela: `{ title, load(route), render(data, route, ctx) }` |
| `test/` | `node --test` (sem dependência) |

## Rotas

`#/hoje` (padrão), `#/portfolio`, `#/portfolio/<slug>[/<aba>]` (abas `tarefas`, `saude`, `bancos`, `memoria`, `prds`), `#/agentes[/<aba>]` (`fila`, `execucoes`, `propostas`, `acessos`; `#/agentes/agente/<agente>` é o detalhe), `#/infra[/<aba>]`, `#/conhecimento[/<id>]` (nó da documentação; `?secao=`, `?projeto=`, `?inteiro=1`, `?caminho=`; abas `incidentes`, `eventos`; ver [conhecimento.md](conhecimento.md)), `#/config` e, no grupo "Gerir", `#/tarefas`, `#/memoria[/<slug>]`, `#/prds[/<slug>]`, `#/bancos`, `#/acessos`, `#/rotinas` (lista), `#/rotinas/pipe` (visão geral da pipe) e `#/rotinas/<id>` (a rotina) e `#/notificacoes[/<aba>]` (abas `canais`, `regras`, `catalogo`; `?alerta=<id>` do link das mensagens abre o alerta). Cada aba é uma página própria que busca só o que desenha; aba inválida volta ao dashboard da tela; slug inválido é descartado; tela desconhecida volta para Hoje. A norma de interface está em [principios-ui.md](../principios-ui.md) (plano em [plano-ui-v2.md](../plano-ui-v2.md)).

## Comportamento

- Leituras abertas; escrita usa `cockpit-api.js` (401 leva ao login com `?next=`; 403/409/422 viram `z-alert` ou aviso com a mensagem do servidor).
- Atualização ao vivo: ver [libs.md](libs.md#atualização-ao-vivo). O orbit é reaproveitado e só recebe `update()` quando o JSON mudou de fato; a seleção do foco é mantida.
- Cada bloco traz uma indicação de estado (ícone + cor + tempo, `lib/status-ui.js`); por linha só quando os horários divergem. Blocos `stale` aparecem como "desatualizado". Sem chips de categoria; ver [principios-ui.md](../principios-ui.md).
- API fora: o Hoje tenta `/cockpit/snapshot.json` (gravado pelo `z-cockpit-collect.timer`); se o arquivo existir, mostra os dados com um aviso e o selo da idade real do snapshot. Sem snapshot, o erro aparece como antes; nada é inventado (`lib/snapshot.js`).
- Faixas de cota vêm de `settings/thresholds`.

## Limites conhecidos

- CPU, memória e disco não têm faixa em `settings/thresholds`: os medidores mostram o valor sem veredito de cor (o z-orbit aplica a regra própria de 60%/90%).
- Rede e internet não aparecem no anel externo do orbit (o orbit mostra só CPU, memória e discos); a rede aparece no card Infraestrutura.
- O coletor `rede` mede a cada 60 s: latência e estado dos alvos só mudam uma vez por minuto, mesmo com a tela atualizando a cada 5 s.
- Cadastro de links https (certificados) sem rota HTTP; certificados ficam em "não se aplica" até alguém usar o CLI.
- Busca, ordenação, tamanho e página das tabelas são preservados nas atualizações (reaplicados pelos controles do zui).
- O zui põe `white-space: nowrap` nas células; o `app.css` libera a quebra de linha.
- Aprovar/rejeitar, editar a próxima ação e resolver incidente só foram verificados até o redirecionamento ao login (sem sessão); o fluxo logado depende do Hil.
- Tarefas propostas rejeitadas viram `descartada` por `PATCH`; não há rota de rejeição dedicada.
- Celular: só não quebra (sidebar vira barra; orbit empilha).
