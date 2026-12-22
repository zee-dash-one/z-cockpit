---
id: cockpit.web.endpoints
title: "App web: telas e endpoints"
summary: "Tabela tela a tela do que cada uma lê e escreve na API, e o mapa do orbit no Hoje. Leia ao mexer numa tela ou ao conferir que rota ela usa e se a escrita exige sessão."
kind: reference
tags: [web, app, api, endpoints]
parent: cockpit.web
status: stable
updated: 2026-12-22
---

# App web: telas e endpoints

## Contexto

Tabela única: para cada tela, as leituras (`GET`) e as escritas (que exigem sessão), mais o mapa do z-orbit do Hoje. Leia ao alterar uma tela, ao adicionar rota ou ao checar permissões de escrita. Contrato das rotas em [../api.md](../api.md); detalhes de tela nos filhos do [índice](../app-web.md).

## Telas e endpoints

| Tela | Leitura | Escrita (exige sessão) |
| --- | --- | --- |
| Hoje | `today`, `projects`, `infra`, `infra/summary` (card Infraestrutura), `jobs?state=requested`, `tasks?status=proposta`, `events?open=1` | nenhuma |
| Portfólio | lista: `projects`; abas do projeto (cada uma busca só o seu): `tarefas` -> `tasks?project=`; `bancos` -> `databases`; `memoria` -> `projects/{slug}/changes?limit=30`; `prds` -> `projects/{slug}/docs?status=vigente`; `saude` (padrão do detalhe) -> `databases` e `tasks?project=` | `PATCH projects/{slug}` (`next_action` ao sair do campo; `is_active`); `PATCH tasks/{id}` / `POST tasks` só com `assigned_to` (atribuir tarefa, lê também `agents`) |
| Agentes | dashboard: `agents/overview`, `agents/runs?limit=50`, `settings/thresholds`, `jobs?state=requested`; `fila`: `jobs?limit=100`, `job-templates`; `execucoes`: `agents/runs?limit=50`; `propostas`: `tasks?status=proposta`; `acessos`: `agents`, `grants`; detalhe do agente: `agents/runs?agent=`, `jobs?limit=100`; relatório/card: `jobs/{id}`, `tasks/{id}/reports` (com `report.actions` e o estado do job da ação) | `POST jobs/{id}/approve` (428 com `confirm_token` -> diálogo de confirmação dupla -> reenvio) e `reject`; `POST jobs/{id}/actions/{action_id}` (ação fixa do relatório: cria o job `requested`; o botão também aprova e responde à confirmação dupla); `POST jobs/from-template` (só `template_id`); `POST tasks/{id}/approve`; `PATCH tasks/{id}` com `descartada` (rejeitar); `PATCH tasks/{id}` com `assigned_to` (atribuir; detalhe do agente lê `tasks?assigned_to=`) |
| Infra & Quotas (`#/infra[/<aba>]`, alias `#/infra-quotas`) | dashboard: `infra/summary`, `infra`, `network`, `settings/thresholds`; rede: `network`; quotas: `infra`, `collect/status`, `settings/thresholds`; backup e bancos: `infra`, `infra/summary`; certificados e host: `infra`; coletores: `infra`, `collect/status` | alvos de sonda: `POST network/targets`, `PATCH`/`DELETE network/targets/{id}`, `POST network/targets/{id}/check` (só o dono) |
| Conhecimento | documentos: `knowledge/tree` (`depth=0` e do projeto), `knowledge/search`, `knowledge/doc/{id}` (`toc=1`, `section=`) ou `doc?path=`; abas `incidentes` e `eventos`: `projects`, `events?limit=60` | `POST events/{id}/resolve` |
| Configuração | `settings/thresholds` | nenhuma (edição em `/cockpit/config/`) |
| Tarefas (`#/tarefas`, abas `#/tarefas/complexas` e `#/tarefas/recorrentes`). Listas escondem `feita` por padrão; o switch **Mostrar feitas** (desligado) e o filtro Estado `feita` mostram. Link com o código da tarefa abre mesmo se ela estiver feita. | `tasks` (traz `kind`, `progress`, `subtasks`, `routine`), `projects`, `routines` (só no formulário) | `POST tasks` (criar/propor), `PATCH tasks/{id}` (título, texto, estado, prioridade, dependências; só o que mudou), `POST tasks/{id}/approve`; `PATCH tasks/{id}` com `assigned_to` (menu "Mais" > Atribuir; lê também `agents`). "Apagar" é estado `descartada` |
| Mudanças (`#/memoria/<slug>`) | `projects`, `projects/{slug}/changes` | `POST projects/{slug}/changes`, `POST projects/{slug}/changes/summaries` |
| PRDs (`#/prds/<slug>`) | `projects`, `projects/{slug}/docs`, `.../docs/{id}` (ler como texto) | `POST projects/{slug}/docs`, `PATCH .../docs/{id}` (vigente, substituído; este com confirmação) |
| Bancos (`#/bancos`) | `databases`, `projects` | `POST databases` (com `monitor` full/metadata), `POST databases/{id}/check`, `DELETE databases/{id}` (digitar o nome; não toca no arquivo) |
| Acessos (`#/acessos`) | `agents`, `grants`, `projects` | `POST agents`, `PATCH agents/{slug}`, `DELETE agents/{slug}` (digitar o slug), `POST agents/{slug}/token`, `POST/PATCH/DELETE grants` |
| Rotinas (`#/rotinas`) | lista: `routines`, `routines/runs?limit=500`, `gate-rules?scope=global`, `routines/catalog`, `routines/settings`, `auth/me`; pipe: `pipeline-events?limit=500`, `routines`, `routines/catalog`; rotina: `routines/{id}`, `routines/{id}/runs`, `pipeline-events?routine_id=`, `routines/runs?limit=200`, mais catálogo, padrões, regras globais e `auth/me` | `POST routines`, `PATCH routines/{id}`, `POST routines/{id}/pause` e `resume`, `DELETE routines/{id}`, `PUT gate-rules`, `DELETE gate-rules/{id}` (só o hil com sessão local) |
| Notificações (`#/notificacoes`) | alertas: `alerts?include_dismissed=true&limit=500`, `alert-deliveries?limit=500`, `alert-channels`, `routines`, `auth/me`; canais: `alert-channels`, `alert-deliveries?limit=200`, `auth/me`; regras: `alerts/settings`, `notify-rules`, `alert-channels`, `alerts/catalog`, `routines`, `auth/me`; catálogo: `alerts/catalog` | `POST alerts/{id}/ack`, `dismiss` e `task`, `POST/PATCH alert-channels`, `POST alert-channels/{id}/test`, `POST/PATCH/DELETE notify-rules`, `PUT alerts/settings` (só o hil com sessão local) |
| Eventos (em Conhecimento) | `events` | `POST events`, `POST events/{id}/resolve` |
| Portfólio (detalhe) | (já listado) | `PATCH projects/{slug}`: `next_action` (ao sair do campo), `is_active`, `stage` |

Mapa do orbit: projetos ativos (`today.active`) na lista e no círculo, com os grupos "Operação" e "Momentum" como `x/y` de sinais conhecidos que estão verdes; **sem `progress`** (a API não tem fonte). Inativos usam o último commit (ou `updated_at`). Anéis de infra: CPU, memória e cada disco do host; some se a amostra estiver `stale` ou fora do ar. Rede e internet não têm coletor e ficam de fora.
