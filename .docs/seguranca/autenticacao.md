---
id: cockpit.seguranca.autenticacao
title: "Segurança: autenticação e autorização"
summary: "Como o principal é decidido, provedores humanos, CSRF, ação exigida por rota, concessões padrão, CLI de usuários e pendências. Leia ao mexer em login, token de agente ou permissão de rota."
kind: reference
tags: [seguranca, auth, csrf, concessoes]
parent: cockpit.seguranca
status: stable
updated: 2026-12-22
---

# Segurança: autenticação e autorização

## Contexto

Autenticação e autorização implementadas em `server/auth/`: toda rota de escrita passa por `require_principal`. Estado: implementado, com pendências no fim. Peça só a seção: `zk show cockpit.seguranca.autenticacao#csrf`. Papéis em [base.md](base.md).

## Visão geral

Código em `server/auth/`. Toda rota de escrita passa por `require_principal`, que devolve um `Principal` imutável (`kind` human|agent, `id`, `display`, `via`).

## Como o principal é decidido

1. **Veio `Authorization: Bearer`?** Então só vale o token de agente (`zc_...`): sha256 comparado com `agents.token_hash` (`hmac.compare_digest`); agente revogado, token adulterado, com espaço ou NUL: **401**. Um Bearer inválido **nunca** cai para o cookie. Se vier `X-Actor` diferente do slug do token: **403**. O autor registrado é o slug do token. Vale em qualquer modo.
2. **Senão, o provedor humano** escolhido por `COCKPIT_AUTH_MODE`.
3. Sem principal: **401**. Principal sem permissão: **403** com a ação e o escopo que faltam.

As concessões são lidas do banco **a cada pedido**: revogar uma concessão (ou o agente) vale no pedido seguinte.

## Provedores humanos (plugáveis)

Interface `HumanAuthProvider` (`server/auth/base.py`): `name`, `authenticate(request)`, `login(...)`, `logout(...)`, `needs_csrf`.

| `COCKPIT_AUTH_MODE` | O que é |
| --- | --- |
| `local` (padrão) | usuário e senha. scrypt (n=2^15, r=8, p=1, sal de 16 bytes, comparação em tempo constante, NFKC). Tabelas `users`, `sessions` e `login_attempts`. Cookie `zc_session`: `HttpOnly`, `Secure`, `SameSite=Strict`, `Path=/cockpit/`, validade deslizante de 12h, teto absoluto de 7 dias; só o sha256 do token fica no banco. Rate limit de login no banco: 5 falhas por usuário e por IP a cada 15 min (a 6ª tentativa é bloqueada mesmo com a senha certa, 429). Erro genérico (não revela se o usuário existe). Senha acima de 1024 bytes é recusada antes do scrypt. Login emite sempre um token novo e revoga a sessão antiga mandada no cookie (sem fixação). |
| `stub` | **só testes e desenvolvimento, não é autenticação**: o humano é o que vier em `X-Actor` (padrão `hil`). O serviço **se recusa a iniciar** sem `COCKPIT_AUTH_STUB_ACK=i-know-this-is-insecure`. |
| `oidc` | esqueleto (`server/auth/oidc.py`): levanta `NotImplementedError` na subida. Marca o ponto de troca. |

`COCKPIT_AUTH_READS`: `open` (padrão; GET anônimo, porque a casca de outro agente lê a API sem login) ou `required` (todo GET exige sessão ou Bearer; só `/api/health` fica aberto). Valor inválido impede a subida.

O header `X-Actor` só vale no `stub`; no `local` é ignorado (exceto o confronto com o slug do token de agente).

## Como trocar o provedor (OIDC, passkeys)

1. Implementar `HumanAuthProvider` (ver o docstring de `server/auth/oidc.py`): `login` valida o fluxo externo e abre uma linha em `sessions` (mesmo cookie, expiração e revogação); `authenticate` devolve `Principal(kind="human", id=<usuário do cockpit>, via="oidc")`.
2. Registrar: `register_provider("oidc", MinhaClasse)` e `COCKPIT_AUTH_MODE=oidc`.
3. Nada mais muda: rotas e autorização só enxergam `Principal`. Só o id `hil` tem poder de dono (`server/auth/principal.py:OWNER_ID`).

## CSRF

Escrita com cookie exige `Origin` (ou, sem ele, `Referer`) com o mesmo host do pedido (`X-Forwarded-Host` ou `Host`, porta padrão normalizada). Sem os dois, `Origin: null` ou outro host: **403**. Também vale em login e logout. Com Bearer não há checagem de origem (não há cookie ambiente).

## Ação por rota

| Rota | Exige |
| --- | --- |
| `POST /api/tasks` | `criar` no escopo (projeto ou servidor). Agente sem `criar` ainda propõe: status forçado a `proposta`, 201 com `note` |
| `PATCH /api/tasks/{id}` | status `feita`/`descartada`: `concluir`; qualquer outro campo ou status: `editar`. Agente não tira uma proposta de `proposta` (só descarta, com `concluir`) |
| `POST /api/tasks/{id}/approve` | só humano `hil` |
| `POST /api/tasks/{id}/dispatch` | só humano `hil`; corpo fechado `{agent, tier}`; cria job `run_agent` `requested` (aprovação do Hil), ou `approved` se o agente tem permissão de execução vigente (`approved_by = "permissão:<agente>"`) |
| `PUT` e `DELETE /api/agents/{agent}/run-grant` | só humano `hil` com sessão do provedor `local` própria (não stub, não sessão emprestada); agente e outro usuário 403, sem sessão 401 |
| `POST/PATCH/DELETE /api/routines*`, `POST /api/routines/{id}/pause|resume`, `PUT/DELETE /api/gate-rules*`, `PUT /api/routines/settings` | mesma regra do `run-grant`: só o `hil` com sessão `local` própria |
| `POST /api/knowledge/changes`, `POST /api/knowledge/changes/{id}/approve|reject`, `GET /api/knowledge/changes/{id}/content` | mesma regra do `run-grant`: só o `hil` com sessão `local` própria (gestão dos docs) |
| `POST /api/knowledge/validate` | qualquer principal autenticado (não grava nada) |
| `POST /api/alerts/{id}/ack|dismiss|task`, `POST/PATCH /api/alert-channels*`, `POST /api/alert-channels/{id}/test`, `POST/PATCH/DELETE /api/notify-rules*`, `PUT /api/alerts/settings` | mesma regra do `run-grant`: só o `hil` com sessão `local` própria, **inclusive o "Ciente", o "Chamar agente" e o dispensar** (ver Alertas) |
| `/api/agents*` e `/api/grants*` (POST, PATCH, DELETE) | só humano `hil` |
| `POST /api/jobs/{id}/approve` e `/reject` | só humano `hil` |
| `PUT /api/settings/today_layout` | só humano `hil` |
| `POST /api/projects/{slug}/changes` e `/changes/summaries` | `editar` no projeto |
| `POST` e `PATCH /api/projects/{slug}/docs` | `editar` no projeto |
| `PATCH /api/projects/{slug}` | `editar` no projeto |
| `POST /api/events` e `/api/events/{id}/resolve` | `editar` no escopo `servidor` |
| `POST /api/sync` | qualquer principal autenticado |
| `POST /api/jobs` | token de produtor (arquivo) **ou** token de agente com `criar` em `servidor` |
| `POST /api/jobs/from-template` | `criar` em `servidor` (humano `hil` ou agente com a concessão); o job ainda exige aprovação |
| `POST /api/projects/{slug}/secrets/{id}/reveal` | só humano `hil` com sessão do provedor `local` (não stub, não sessão emprestada); `prod` sempre 403 |
| `POST /api/auth/login`, `/logout` | sem principal; checagem de Origin |
| `GET /api/auth/me` | principal atual ou 401 |

Escopos: concessão `projetos` com um projeto vale só nele; com projeto vazio vale em todos; `servidor` é separada (não é herdada de "todos os projetos"). O cadastro de usuários humanos é só pela CLI: não há rota HTTP para criar usuário ou trocar senha.

## Padrão das concessões (vai mudar)

`POST /api/agents` aceita `default_grants`: `"all"` (**padrão atual, decisão do Hil**: concessão projetos-todos e concessão servidor, ambas com criar, concluir e editar) ou `"none"` (sem concessões; o agente só propõe). **O padrão vai mudar para `"none"`** quando o Hil decidir; a aplicação já é real e testada com concessões limitadas.

## CLI de usuários

`python -m server.auth.cli set-password <user> | list-users | disable <user> | enable <user> | revoke-sessions <user>`. A senha vem de `getpass` (duas vezes, mínimo 12 caracteres), nunca é impressa nem registrada; trocar a senha revoga as sessões. Rode como o dono do banco (`zcockpit`).

**Sessão emprestada a um agente:** `sudo -u zcockpit env COCKPIT_DB=/opt/data/z-cockpit/cockpit.db /opt/z-cockpit/venv/bin/python -m server.auth.cli grant-session hil` pede a senha uma vez no terminal do Hil, confere e grava um token de sessão que vale 3 minutos (`--minutes`, máximo 10) em `/opt/data/z-cockpit/.loan-session` (0640, grupo `zcockpit`). Não renova (o teto absoluto cai no fim do empréstimo) e nem a senha nem o token são impressos. O agente o usa como cookie `zc_session` e apaga o arquivo no fim. A sessão é do próprio `hil`, então vale as mesmas permissões dele.

`--hold` (atalho: `mcmds cockpit-acesso [minutos]` ou o menu do `melchior-commands`, padrão 30, máximo 60) fica em primeiro plano: Ctrl+C, SIGTERM ou fechar o terminal revoga a sessão e apaga o arquivo. Se o processo morrer à força, vale o prazo.

## Pendências da autenticação

- Nginx: hoje remove `Cookie` e `Authorization` em `/cockpit/api/`; precisa repassá-los (e `Origin`, `Host`, `X-Real-IP $remote_addr`, `X-Forwarded-Host`) para o `local` e os tokens funcionarem.
- Publicar `web/login/` em `/cockpit/login/` e fazer a casca apontar para ele (a casca é de outro agente).
- Provedores externos (OIDC, passkeys) e MFA.
- Leituras seguem abertas (`COCKPIT_AUTH_READS=open`) enquanto a casca lê sem login; trocar para `required` depois que ela souber entrar.
- Rate limit de escrita por IP (60/min) previsto na seção abaixo continua só no nginx.
- Limite de login por usuário permite que um atacante bloqueie o Hil por 15 min digitando senhas erradas (troca aceita por segurança); o IP do atacante também é bloqueado.
