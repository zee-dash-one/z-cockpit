---
id: cockpit.web.rotinas
title: "App web: tela de Rotinas"
summary: "Tela #/rotinas: lista, visão geral da pipe e a rotina (formulários, regras globais, padrões), código, testes e lacunas da API que a tela contorna. Leia ao mexer em rotinas-view/ui."
kind: reference
tags: [web, app, rotinas, agendamento]
parent: cockpit.web
status: stable
updated: 2026-12-21
---

# App web: tela de Rotinas

## Contexto

Tela de Rotinas (plano 09, fase 3, primeira parte): três páginas (`#/rotinas`, `#/rotinas/pipe`, `#/rotinas/<id>`) em `views/rotinas.js`, com lógica pura em `lib/routines-view.js` e UI em `lib/routines-ui.js`. Leia ao alterar a tela ou o formulário de rotina. Contrato em `server/api_routines.py`; arquitetura em [../agendamento.md](../agendamento.md). Notificações em [notificacoes.md](notificacoes.md).

## Tela de Rotinas

Código: `lib/routines-view.js` (lógica pura: estados, textos, validação local, corpos, erros, chamadas), `lib/routines-ui.js` (formulários e painéis), `views/rotinas.js` (as três páginas). Contrato: `server/api_routines.py`. Testes: `test/routines-view.test.js` e `test/router.test.js`. A tela **Notificações** está em [notificacoes.md](notificacoes.md).

- **Lista** (`#/rotinas`): por rotina, nome (link), id, dono, resumo, scripts com links para o catálogo, estado (ativa, pausada, pausada por falhas, desligada), gatilho, ação, próximo disparo, último disparo e resultado (ícone+cor+tempo, `status-ui.js`, sem chips), decisão e motivo do portão e uso de hoje ("2 de 5 hoje" com o limite da regra `limite_dia` da rotina ou da global). Acima da lista: filtros **Nome**, **Id**, **Projeto** e **Status**. Nome e id são texto; projeto e status são listas. O projeto vem de `GET /api/knowledge/automation` (catálogo de scripts). Sem projeto vira a opção `sem projeto`. O filtro fica no `sessionStorage` (`cockpit.rotinas.list`) e redesenha a lista no lugar. Exemplo: nome `radar`, projeto `huggin-radar` e status `desligada` deixa só `huggin-radar-coleta`. **Limpar filtros** volta a lista inteira. Abaixo: "Nova rotina" (recolhível), regras globais, padrões de concorrência (leitura) e o guia "Como funciona".
- **Rotina** (`#/rotinas/<id>`): resumo, cadeia de scripts, Pausar/Retomar (a pausa por falhas pede atenção) e Apagar (confirma digitando o nome); editar; regras de execução (listar, adicionar, editar, remover); concorrência e recursos; **disparos** (estado, decisão do portão e motivo, tentativa, tipo de falha, job ligado, resultado) e **linha do tempo da pipe** agrupada por disparo (vencida, portão, job, execução, resultado).
- **Ações da lista e do detalhe**: Ativar e Desativar alteram o agendamento e preservam a pausa existente. Retomar libera uma rotina ativa que estava pausada. Rodar agora solicita um disparo para o próximo tick disponível, mantém o próximo horário e exibe o número do disparo. O portão decide e o histórico mostra o motivo. Cada ação atualiza a tela.
- **Pipe** (`#/rotinas/pipe`): últimos 500 eventos de todas as rotinas, filtros por rotina, tipo e severidade (a severidade é filtrada no cliente, a API não filtra) e paginação de 25 (Anterior/Próxima), sem refetch ao filtrar.
- **Vocabulário fechado**: ações e tipos de regra vêm de `GET routines/catalog`, e o formulário dos parâmetros é gerado do JSON Schema do servidor (inteiro com mínimo e máximo, lista, texto, escolha, anulável). Ação "ainda não implementada" aparece desabilitada com a explicação; gatilho `evento` também. Sem catálogo vale uma cópia mínima (`CATALOG_FALLBACK`, só `despachar_tarefas`) com aviso. "Sem limite / livre / padrão global" é escolha explícita e vai como `null` (nunca omissão); campo anulável nasce em "Definir", não em "Livre".
- **Corpos**: `POST routines` leva todos os campos; `PATCH` só o que mudou (voltar ao padrão global manda `null`; sem mudança não envia); `PUT gate-rules` leva sempre `routine_id` (`null` = global), `kind`, `params` completo e `enabled`.
- **Validação local** espelha o servidor (nome, dono, ação, cron de 5 campos com só dígitos e `* , - /`, intervalo 1..10080, fuso, tentativas 0..3, esperas 1..1440, timeout 1..1440, parâmetros por tipo, janela HH:MM e início diferente do fim, `recursos` com pelo menos um limite). O servidor valida de novo e o **422** (`[{field, message}]`) aparece embaixo do campo (`trigger.expr`, `action.params.max_jobs`, `params.inicio`...); campo que a tela não conhece vai para o alerta geral.
- **Escrita**: só `hil` com sessão **local**. Lê `auth/me`; sem sessão, modo stub ou conta que não é o dono, os formulários e botões ficam desabilitados e o alerta manda reativar a senha (`mcmds cockpit-senha`); o GET continua visível. 401/403 tardios mostram o mesmo alerta e desligam o formulário. Escritas usam `redirectOn401: false`. Texto da API é sempre texto (`h()`).
- **Estado vazio**: explica o que é uma rotina, que o relógio (`tick`) liga as rotinas e, se houver rotina com horário vencido há mais de 2 min, avisa que o relógio parece parado.

### Lacunas da API

- **Último tick**: não há rota nem evento de "tick ok" (só `tick.slow`). O aviso de relógio parado é inferido do `next_due_at` vencido; com zero rotinas não dá para distinguir relógio desligado de relógio sem o que fazer.
- **Concorrência ao vivo**: `routines/settings` só traz os limites; não há quantos jobs rodam agora. A tela mostra os disparos em aberto (`routines/runs`, últimos 200) e os limites.
- **Uso de hoje**: calculado no cliente a partir de `routines/runs` (`counted` e `local_day`, até 500 disparos); a rotina não devolve o contador nem o limite vigente.
- **Último resultado e próximo disparo**: o `next_due_at` vem da rotina; o último disparo vem de `routines/runs` (limite 500, pode faltar para rotina antiga e quieta).
- **Ações da lista e do detalhe**: Ativar e Desativar alteram o agendamento e preservam a pausa existente. Retomar libera uma rotina ativa que estava pausada. Rodar agora solicita um disparo para o próximo tick disponível, mantém o próximo horário e exibe o número do disparo. O portão decide e o histórico mostra o motivo. Cada ação atualiza a tela.
- **Pipe**: `pipeline-events` não filtra por severidade nem tem cursor de página (só `since_id` e `limit` até 500); filtro e página são do cliente.
- **Padrões globais** (`PUT routines/settings`): a tela só lê; a edição ficou fora desta parte.

## Detalhes de exibição

- **Rotinas, regra `so_avisar`**: o parâmetro `severidade` (`info|aviso|critico`, padrão `aviso`) sai do JSON Schema do catálogo como lista (mesmo mecanismo das demais regras; rótulo "Severidade do aviso" e efeito de cada opção em `enumLabel`). A regra antiga `{}` aparece sem parâmetros e, ao salvar, grava `{"severidade": "aviso"}`.
