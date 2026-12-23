---
id: cockpit.api.agentes
title: "API: contexto do agente, agentes, concessões e execuções"
summary: "Contexto que o agente consulta antes de editar, cadastro de agentes e tokens, concessões de escrita, execuções e visão geral. Leia ao tratar permissões de agente."
kind: reference
tags: [api, agentes, concessoes, tokens, contexto]
parent: cockpit.api
status: stable
updated: 2026-12-23
---

# API: contexto do agente, agentes, concessões e execuções

> **TL;DR:** Rotas: `GET /api/agent/context`, `/api/agents` (GET, POST, PATCH, token, DELETE), `/api/grants` (GET, POST, PATCH, DELETE), `GET /api/agents/runs`, `GET /api/agents/overview`.

## Contexto

O que o agente consulta antes de editar (`/api/agent/context`), como agentes e concessões são geridos e como ver execuções recentes. Faz parte da referência da API: índice em [api.md](../api.md).

## Contexto do agente

### `GET /api/agent/context?project=<slug>`

A chamada que o agente faz antes de editar um projeto. Aceita `Authorization: Bearer zc_...` (mostra as permissões daquele agente) ou a sessão humana.

| Campo | Conteúdo |
| --- | --- |
| `project` | slug, nome, categoria, estágio, ativo, geladeira, próxima ação, revisão, sinal |
| `access` | caminho local, remote (sem credenciais), branch de referência, se é git |
| `tasks` | tarefas abertas do projeto e do servidor (`proposta`, `aberta`, `em_andamento`), cada uma com `assigned_to` |
| `assigned_to_me` | só com token de agente: tarefas abertas atribuídas ao slug do token, do projeto pedido e do servidor. Sem token a chave não existe |
| `decisions` | decisões (ADR) do projeto |
| `docs` | versões vigentes de PRD e especificação, sem o corpo |
| `memory` | último resumo, 10 registros recentes, `full_count`, `needs_summary` |
| `server_health` | resumo real dos coletores: `state` (`ok`, `degraded` ou `unknown`), `collectors` (estado e idade), `problems`, `never_ran`, pior `quota`, último `backup`, `cert` mais próximo, `docker` e `notifications` |
| `permissions` | ações do autor (`criar`, `concluir`, `editar`) no projeto e no servidor, a partir das concessões do principal autenticado; `enforced: true` (as rotas de escrita aplicam as mesmas regras). Sem credencial, tudo `false` e `actor: null` |
| `rules` | as regras de trabalho com o cockpit |

Permissões: `hil` tem todas. Um agente cadastrado tem as ações das concessões ativas (por projeto, para todos os projetos, ou de servidor). Um autor desconhecido não tem nenhuma. As rotas de escrita ainda não aplicam essas permissões.

## Agentes e concessões

Toda permissão é do Hil primeiro. Agentes recebem e perdem concessão. Revogar nunca apaga: grava `revoked_at`, e o histórico fica.

### `GET /api/agents?include_revoked=false` · `GET /api/agents/{slug}`

Agentes com as concessões ativas. Nunca devolve token nem hash.

### `POST /api/agents` (escrita)

Só o humano `hil`. Corpo: `{ "slug": "codex", "name": "Codex CLI", "ssh_key_ref": "id_ed25519_codex_zserver01", "default_grants": "all" }`. `default_grants`: `"all"` (padrão, decisão do Hil: concessão projetos-todos e servidor com criar, concluir e editar) ou `"none"`; **o padrão vai mudar**. O `slug` é o autor do agente; `hil` é reservado. Resposta **201** com o agente e o **token, mostrado só nesta resposta** (começa com `zc_`). O banco guarda apenas o sha256. **409** se o slug existe.

### `PATCH /api/agents/{slug}` · `POST /api/agents/{slug}/token` · `DELETE /api/agents/{slug}` (escrita)

Muda nome ou chave; troca o token (o anterior deixa de valer e o novo aparece só na resposta); revoga o agente e todas as concessões dele.

### `GET /api/grants?agent=&project=&include_revoked=false`

Concessões, com agente, escopo, projeto, ações, quem concedeu e quando.

### `POST /api/grants` (escrita)

```json
{ "agent": "codex", "scope": "projetos", "project": "z-cockpit", "actions": ["concluir", "editar"] }
```

- `scope`: `projetos` (com `project`, ou sem ele para todos os projetos) ou `servidor` (sem `project`).
- `actions`: subconjunto de `criar`, `concluir`, `editar`. Sem `criar`, o agente só propõe tarefas.
- **409** se já há concessão ativa para o mesmo agente, escopo e projeto (use `PATCH`).

### `PATCH /api/grants/{id}` · `DELETE /api/grants/{id}` (escrita)

Troca as ações (`{ "actions": [...] }`) ou revoga a concessão.

As permissões aparecem em `GET /api/agent/context`. As rotas de escrita ainda não as aplicam (decisão do Hil: travar depois).

## Agentes: execuções e visão geral

Estas rotas são registradas **antes** de `/api/agents/{slug}`, por isso `runs` e `overview` não viram slug
(e esses slugs são reservados no cadastro de agentes).

### `GET /api/agents/runs?agent=&status=&limit=`

`agent_runs` mais recentes primeiro (`limit` 1..200, padrão 50). `quota_before`/`quota_after` = tokens usados do agente
em `agent-control.sh status` (janela mais longa disponível), NULL se o script faltar ou vier malformado.

### `GET /api/agents/overview`

`recent_runs` (10), `failures_24h`, `queue` (`requested`, `approved`, `running`), `quota` (última linha por provider e janela,
com `reset_at` quando a medição trouxe a data de reinício) e `"9router": "não monitorado"`.

Grok: `reset_at` da linha `grok:plan` / `monthly` é o `resets_at` do retrato. O card do agente mostra "Ciclo mensal reinicia em" com essa data.

Codex: a tela lê `codex_plan.windows[]`. `codex_windows` continua na API como as janelas da própria conta (5 h e semanal). `codex_paid` diz se o
plano é pago: há uma janela de 5 h ou semanal que ainda não renovou na última medição (vale até 7 dias, mesmo velha, para uma falha
passageira do coletor não mudar a decisão). **Uma regra só** (`codex_quota.codex_local_applies`): conta paga usa as janelas da conta; sem
elas vale o teto local mensal (`codex:tokens`, `codex:requests`), que é o limite do plano gratuito. Com conta paga o coletor de cotas não
grava as linhas `codex:*` do agent-control, e cada leitor (`overview.quota`, Infra, alertas e a pior cota) ignora as já gravadas. As
janelas de taxa locais (1 min e 30 min) continuam.

`codex_plan` traz cada janela oficial com `state` (`ok`, `failed`, `stale`, `missing`) e a última medição preservada; as linhas
`codex:plan` de `quota` levam `state` e `available`. Ver [armazenamento das cotas](../codex-quotas/armazenamento.md).

## Skills (Agentes · Skills)

Fonte: repositório `z-skills` (skills e fluxos de `fluxos/`, agrupados por tema em `skills_core.THEMES`). `GET /api/skills` (acervo, quem tem instalada, e as nossas fora dele), `GET /api/skills/item?id=`, `POST /api/skills/requests` (só o hil: `save`, `create`, `install`, `import`) e `GET /api/skills/requests/{id}`. A API só grava o pedido em `/opt/data/z-cockpit/skills/inbox`; quem aplica, commita, envia e faz o inventário é `z-cockpit-skills.service` (usuário `melchior`, `server/skills_sync.py`). Contêineres (MALICE, CUBU) são só leitura.

## Sincronia com o GitHub (Portfólio)

`GET /api/git`, `POST /api/git/sync {repo?, check?}` (só o hil) e `GET /api/git/sync/{id}`. Quem roda o git é `z-cockpit-git.service` (usuário `melchior`, `server/git_sync.py`): commita o que está solto, traz com rebase e envia a branch atual (nunca troca de branch nem força). Em conflito desfaz o rebase, envia `sync/<host>-<sha>` e abre o PR (`gh`; sem login, mostra o link). Junte o PR com **merge**, não squash. Recusa segredo, arquivo acima de 50 MB, repositório de outro dono e projeto com agente rodando.
