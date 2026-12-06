---
id: cockpit.infra-rede.certificados
title: "Infra: certificados, backup, bancos, quotas e limites"
summary: "Coletor `tls`, cadastro de links `prod` (sem rota HTTP), sinais de backup, bancos e quotas no InfraPulse e os limites do que não existe. Leia ao cadastrar link ou ao mexer nesses sinais."
kind: reference
tags: [infra, certificados, tls, backup, quotas]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-06
---

# Infra: certificados e demais sinais

## Contexto

**TL;DR:** o coletor `tls` só olha links `prod` https cadastrados via `python -m server.linkreg`; sem link, `na`. Backup, bancos e quotas reaproveitam `derive.py`. Ver [certificados](#certificados), [demais sinais](#backup-bancos-e-quotas-no-infrapulse) e [limites](#limites-e-o-que-não-existe). Estados em [estado.md](estado.md).

## Certificados

O coletor `tls` (1 h) lê **só** `project_links` com `env='prod'` e `https`, de projetos não arquivados. Sem link, nenhum certificado é monitorado e o InfraPulse diz `na` ("nenhum certificado monitorado"), nunca verde.

**Cadastro de links: não existe rota HTTP.** Verificado: nenhum handler escreve em `project_links`. Para o dono cadastrar na mão:

```
python -m server.linkreg add <slug> <url> [--internal] [--env prod] [--kind deploy] [--label ...]
python -m server.linkreg list [slug]
python -m server.linkreg remove <id>
```

Valida a URL (https; sem credenciais; sem espaço ou controle; porta válida; até 2048 caracteres; sem `localhost`, loopback, link-local ou IP reservado a menos que `--internal`; o coletor revalida depois de resolver o nome). Atenção: **um link https `prod` liga também o uptime** (coletor `http`, a cada 2 min, uma requisição GET por link) e o sinal `uptime` do projeto.

**Lacuna e proposta (o Hil decide):** criar `POST/DELETE /api/projects/{slug}/links` só para o dono humano (mesmo padrão de `/api/databases`), com a validação do `linkreg` (reaproveitável), `extra="forbid"`, limite por projeto e evento `note` ao cadastrar. Hoje a rota não existe porque o link também liga o uptime (requisição de saída) e o Hil não pediu.

## Backup, bancos e quotas no InfraPulse

Reaproveitam `server/derive.py` e a régua do usuário; o frescor é o do coletor (`collector_states`):

- `backup`: pior serviço (`backup_signal`); sem backup observado: `unknown`.
- `bancos`: pior banco SQLite (`database_items`); nenhum registrado: `na`; banco sem medição ainda deixa o estado em `unknown`.
- `quotas`: pior janela diária/semanal/mensal (`quota_overview`); `1m`/`30m` são rate limit e ficam de fora, como no RAG.
- Régua do sinal desligada pelo usuário: `na` ("sinal desligado na régua").

## Limites e o que não existe

- Nenhum handler sonda, resolve nome, abre socket ou executa comando (teste vermelho com `getaddrinfo`/`socket` quebrados).
- Sem HTTP nas sondas, sem leitura de conteúdo, sem envio de bytes.
- Faixas privadas (10/8, 192.168/16, 100.64/10 do Tailscale) são alvos válidos; loopback e link-local, não.
- Escrita só do dono humano; agente com token só lê.
- Latência é de uma medição por minuto: não há percentil nem histórico na API ainda (as linhas existem em `net_samples`).
- Free tiers, DNS externo (o bloco `dns` do `/api/infra`) e terminal web continuam "não monitorado".
