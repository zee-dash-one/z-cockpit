---
id: cockpit.api.cofre
title: "API: segredos (cofre zvault)"
summary: "Listagem de metadados de segredos do projeto e reveal (só `hil`, sessão local). Leia ao mexer no cofre pela API."
kind: reference
tags: [api, cofre, segredos, reveal]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: segredos (cofre zvault)

> **TL;DR:** Rotas: `GET /api/projects/{slug}/secrets` e `POST /api/projects/{slug}/secrets/{id}/reveal`. Desenho em [cofre.md](../cofre.md).

## Contexto

Só metadados no banco; o valor só sai pelo reveal, restrito ao humano `hil` com sessão `local`. Faz parte da referência da API: índice em [api.md](../api.md).

## Segredos (cofre zvault, fase 3)

Só metadados; nenhum valor é guardado no banco. Desenho em [cofre.md](../cofre.md).

`GET /api/infra` → `cofre`: `{state, level, vault, reason, observed_at, age_s, counts{total, present, missing_required, overdue, near_due}, attention[até 10: project, env, key, level, reason]}` (antes era "não monitorado").

### `GET /api/projects/{slug}/secrets`

`{ sampled_at, project, vault, signal, items, access, can_reveal, reveal_refusal, clipboard_ttl_s }`, com `Cache-Control: no-store`. `vault`: estado do cofre (`state` da observação e `vault`: `open|locked|not_configured|error|unknown`). Cada item: `id, env, key, ref, sensitivity, required, present, rotate_days, last_rotated_at, last_used_at, last_seen_at, rotation {pct, due_at, days_left, overdue}, level, reason, critical, reveal ("yes"|"confirm"|"cli")` e, em prod, `cli` com o comando `zvault get`. `access`: os 20 acessos mais recentes (`ts, actor, action, result, env, key`).

### `POST /api/projects/{slug}/secrets/{id}/reveal` (só o humano `hil`, sessão `local`)

Corpo opcional `{ "confirm": "<CHAVE>" }` (obrigatório em `homol`). Responde `{ env, key, value, clipboard_ttl_s }` com `no-store`. **403** em `prod` (detalhe com `zvault get <slug> prod <CHAVE>`), no modo `stub`, para agente, outro humano ou sessão emprestada; **409** sem confirmação em homol ou chave ausente no cofre; **423** cofre trancado; **503** broker ou token indisponível; **404** segredo de outro projeto ou chave sumida. Todo resultado (menos o 409 de confirmação) grava `secret_access`. Não existe rota de rotação: rotação é `zvault rotate` no terminal.
