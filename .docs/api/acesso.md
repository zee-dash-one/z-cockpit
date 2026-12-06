---
id: cockpit.api.acesso
title: "API: estado, acesso e autenticação"
summary: "Estado da API (v0.1), acesso externo, login por cookie, token de agente, CORS/origem e códigos 401/403/429. Leia ao autenticar ou chamar qualquer rota de escrita."
kind: reference
tags: [api, autenticacao, sessao, seguranca]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: estado, acesso e autenticação

> **TL;DR:** Rotas: `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me`. Escrita sempre exige principal autenticado; leitura é aberta por padrão.

## Contexto

Como falar com a API: onde ela roda, como se autentica (cookie `zc_session` ou `Bearer zc_...`) e o que significam 401, 403 e 429. Faz parte da referência da API: índice em [api.md](../api.md).

## Estado e acesso

Estado: **v0.1, escrita liberada sem autenticação** (`COCKPIT_READONLY=0` em `/etc/z-cockpit/cockpit.env`). Decisão do Hil (01/12/2026): deixar tudo permitido até o sistema funcionar; depois a trava volta, só para o usuário `zcockpit`. O padrão do código continua `COCKPIT_READONLY=1`.

- Serviço: `uvicorn server.app:app` em `127.0.0.1:9090` (unidade `z-cockpit.service`, usuário `zcockpit`).
- Acesso externo: `https://<COCKPIT_HOST>/cockpit/api/…` pelo nginx, só de `COCKPIT_LAN_CIDR`, loopback e `COCKPIT_TAILNET_CIDR`.
- Documentação interativa local: `http://127.0.0.1:9090/docs` (OpenAPI gerado pelo FastAPI).
- Tudo em JSON. Datas em UTC, ISO 8601.

## Autenticação

Implementada (ver [seguranca.md](../seguranca.md)). Toda escrita exige um principal autenticado:

- **Agente:** `Authorization: Bearer zc_...` (token mostrado uma vez em `POST /api/agents`). O autor é o slug do token; `X-Actor` diferente dele dá 403.
- **Humano (`COCKPIT_AUTH_MODE=local`):** `POST /api/auth/login` define o cookie `zc_session` (HttpOnly, Secure, SameSite=Strict, `Path=/cockpit/`, 12h deslizante, 7 dias no máximo). Escrita com cookie exige `Origin` (ou `Referer`) do mesmo host.
- **Leituras:** abertas por padrão (`COCKPIT_AUTH_READS=open`); com `required`, todo GET exige sessão ou Bearer (menos `/api/health`).

Códigos: **401** sem credencial válida (ou token revogado/adulterado); **403** autenticado sem permissão (a mensagem diz a ação e o escopo que faltam), ação só do humano feita por agente, `X-Actor` que não confere com o token, ou origem recusada (CSRF); **429** login bloqueado (5 falhas por usuário ou IP em 15 min).

### `POST /api/auth/login`

Corpo exato: `{"username": "...", "password": "..."}` (campo extra ou tipo errado: 422/400, sem eco da senha). Resposta: `{"principal": {...}, "mode": "local"}` e `Set-Cookie`. Erro de credencial é sempre 401 com a mesma mensagem.

### `POST /api/auth/logout`

Revoga a sessão do cookie e limpa o cookie. Idempotente (200 mesmo sem sessão).

### `GET /api/auth/me`

`{"principal": {"kind": "human|agent", "id", "display", "via", "is_owner"}, "mode": "..."}` ou 401. Aceita cookie ou Bearer.
