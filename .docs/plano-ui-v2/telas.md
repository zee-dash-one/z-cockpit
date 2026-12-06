---
id: cockpit.design.plano.telas
title: "Plano UI v2: visão, verificação e aplicação por tela"
summary: "Visão da UI v2, o que foi verificado em 04/12/2026 (front, API, OpenCode, z-vault, senha) e a tabela do que muda em cada tela (essencial, secundário, chips, ações). Leia ao aplicar os princípios."
kind: plan
tags: [design, ui, telas, plano]
parent: cockpit.design.plano
status: stable
updated: 2026-12-06
---

# Plano UI v2: visão, verificação e aplicação por tela

## Contexto

Frente B do plano de 04/12/2026: cada área abre num dashboard de números e alertas, abas viram páginas e o estado de qualquer coisa é um elemento só (ícone, cor e tempo). A seção 2 registra o que foi verificado no código e no host naquele dia; a 3 traz a tabela por tela (E essencial, S secundário, C chips cortados, A ações). Norma: [princípios](../principios-ui.md).

## 1. Visão

O cockpit fica com uma cara só: cada área abre num **dashboard de números e alertas**, as abas são **páginas**, o detalhe custa **mais um clique**, e o estado de qualquer coisa é **um elemento só** (ícone + cor + tempo) vindo de um helper único (`lib/status-ui.js`). Em cima disso, o Hil passa a **atribuir tarefas a agentes** a partir do projeto ou do agente em dois cliques, vê o **uso do OpenCode** na aba Quotas, e o ecossistema ganha um **cofre de segredos (z-vault)** com a mesma premissa de segurança do CUBU.

## 2. O que foi verificado (04/12/2026)

- Front `web/app`: 11 views, 25 libs, 16 arquivos de teste (`node --test`). Infra & Quotas já segue os princípios (dashboard, abas, detalhe com Voltar, meters nativos com faixa do usuário, busca com aliases e `/`, `whenBadge` de uma indicação por bloco).
- Inventário de chips: 109 chamadas `chip(`/`levelChip(`/`ageBadge(` em 15 arquivos (tabela em [principios-ui.md](../principios-ui.md#inventário-de-chips-04122026-grep-chiplevelchipagebadge)).
- `app.js` envelhece os selos reescrevendo `el.lastChild.data` dos elementos com `data-age-s` (linha ~95): o novo componente de status precisa terminar num nó de texto.
- API: tarefas **não têm responsável** (`tasks` sem coluna de agente). Jobs da UI só por **modelo fixo** (`POST /api/jobs/from-template` aceita só `{template_id}`); `run_agent` (agent, tier, prompt, project) **não define diretório de trabalho**: "atribuir ao projeto X" hoje não faz o agente trabalhar em X. Agentes executáveis: `claude, codex, gemini, opencode, agy` (`server/jobs_core.py:AGENTS`); identidades com token ficam em `agents` (slugs como `claude-code`).
- OpenCode local: `~/.local/share/opencode/opencode.db` (v2.4.3). `session_message` (`type='assistant'`) traz `model.providerID`, `model.id`, `tokens.{input,output,reasoning,cache.read,cache.write}`, `cost` e `error.type`; há `provider.free-limit` (16 ocorrências, com `retryAfterMs`) e `provider.quota` (6). **O mesmo arquivo tem as tabelas `account` (access/refresh token) e `credential` (valor)**: o `zcockpit` não pode ganhar leitura dele. Uso agregado: `opencode/hy4-flash-free` 2575 respostas, `opencode/deepseek-v4.1-flash-free` 1730, alguns `google/*` pagos (custo > 0). O `agent-control.sh` já reporta `opencode` (só semanal, só o que passa pelo `agent-fallback.sh`) e o `rate-limiter.sh` reporta 1m/30m.
- OpenCode Zen (pesquisa rápida): **nenhum limite publicado** para modelos grátis; estouro devolve 429 `FreeUsageLimitError` ("Free usage limit reached", sugere assinar o OpenCode Go); a lista de modelos grátis muda. Fontes: [opencode.ai/docs/zen](https://opencode.ai/docs/zen), [opencode.ai/docs/go](https://opencode.ai/docs/en/go/), [issue #42074](https://github.com/anomalyco/opencode/issues/42074), [manifest.build 429](https://manifest.build/errors/opencode-zen/429-freeusagelimiterror-60fcef/). Sites de terceiros que citam "100 pedidos/dia" (opencode.asia) **não são confiáveis**. Aprofundar na tarefa 34.
- z-vault: repo local `/data/git/z-one/z-vault` com 1 commit só de documentação (`AGENTS.md`, `.docs/cofre.md`, `.todo/01..03`). **O remoto `git@github.com:zee-dash-one/z-vault.git` não existe** ("Repository not found"). Os documentos citam o caminho `/data/git/z-one/zvault` (errado: a pasta é `z-vault`).
- Senha: `/etc/z-cockpit/cockpit.env` em modo `stub` desde 04/12/2026 20:03 (-03). O retorno automático é o `zc-auth-revert.timer` **transitório** (`/run/systemd/transient/`, `OnActiveSec=1d`): copia `cockpit.env.bak-auth-local` e reinicia `z-cockpit.service`. **Um reboot antes de 05/12 20:03 cancela o retorno e o stub fica.** `z-cockpit-runner.timer` e `z-cockpit-agent-runner.timer` disparam a cada minuto.

## 3. Aplicação por tela (B)

Legenda: **E** = essencial (nível 0/1, visível), **S** = secundário (vai para aba ou detalhe), **C** = chips cortados, **A** = ações.

| Tela | E | S (mais cliques) | C | A |
| --- | --- | --- | --- | --- |
| **Hoje** | avisos; orbit; cartão Infra (1 status); Aprovações pendentes (contador + 3 primeiras, link para `#/agentes/fila`); incidentes (contador + 3) | atenções além de 5 ("ver todas" no Portfólio); carga cognitiva vira 1 cartão de número | `levelChip` por projeto → `status`; "job X"/"tarefa proposta" → texto + ícone; contadores → `countBadge` | nenhuma escrita (só links) |
| **Portfólio (lista)** | grade de cartões dos **ativos** (≤3): status de saúde, próxima ação, idade do último commit, ação "Atribuir tarefa" (onda 3); números no topo (ativos, parking lot, com alerta) | tabela do resto (parking lot) com busca inteligente | "ativo/parking lot" → seção; estágio → texto; `levelChip` → `status` | "Atribuir tarefa" (onda 3) |
| **Projeto (detalhe)** `#/portfolio/<slug>` | resumo: próxima ação editável, 1 status de saúde, contadores (tarefas abertas, propostas, bancos com problema), atalhos | abas `#/portfolio/<slug>/<aba>`: `tarefas`, `saude` (eixos RAG), `bancos`, `memoria`, `prds` | 3 chips do cabeçalho → 1 status + texto; "salvo" → texto de status | "Atribuir tarefa" (modal com projeto pré-preenchido), ativo, estágio |
| **Agentes** `#/agentes` | números (falhas 24 h, aguardando aprovação, rodando, quota mais alta); faixa Em alerta; **grade de cartões por agente executável** (última execução como status, até 3 meters de quota com faixa do usuário, "Atribuir tarefa") | abas: `fila` (jobs, aprovar/rejeitar, criar por modelo), `execucoes`, `propostas`, `acessos` (só leitura, link para `#/acessos`); detalhe `#/agentes/agente/<agente>` (execuções, tarefas atribuídas, concessões, link para a quota) | fila de 5 chips → cartões de número; tipo/escopo/slug → texto; estado de job/run → `flowState` | aprovar/rejeitar (fila), criar job de modelo, "Atribuir tarefa" |
| **Infra & Quotas** | já conforme | — | `stateChips` (2 chips) → `status(statusOf())`; "dado em dia" → check + tempo; fila de chips de bancos → números; coletores → status | sem mudança |
| **Conhecimento** | busca no índice (busca inteligente) | abas `incidentes` e `eventos` | tipo → texto; severidade → ícone de status | resolver incidente |
| **Configuração** | cartões por sinal com as faixas efetivas em números | — | "desligado" → texto | link para `/cockpit/config/` |
| **Tarefas** | tabela com busca inteligente (estado, prioridade, projeto, responsável), filtros em `sessionStorage`, contador de propostas | corpo da tarefa no diálogo | estado → `flowState`; origem → texto | 1 primária ("Editar"); "Mais": aprovar, mudar estado, atribuir (onda 3) |
| **Mudanças / PRDs** | seletor de projeto + tabela | texto do PRD no diálogo | tipo/ambiente → texto; estado do PRD → ícone | registrar, tornar vigente, substituir |
| **Bancos** | tabela com 1 status por linha, idade uma vez no cabeçalho | detalhe do motivo | 3 sinalizadores → 1 ícone + texto em "Observação" | registrar, checar, remover |
| **Acessos** | tabela de agentes e de concessões | — | escopo/ações → texto; revogado → status `fail` | criar, editar, revogar, token de uso único |
| **Login** (`web/login/`) | campo, erro em `role=alert`, foco no primeiro campo | — | — | entrar |
