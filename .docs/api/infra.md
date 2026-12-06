---
id: cockpit.api.infra
title: "API: infra, CPU ao vivo, resumo e incidentes"
summary: "Estado de infra, CPU e memória ao vivo, resumo InfraPulse e eventos/incidentes. Leia ao consumir `/api/infra*` ou `/api/events`."
kind: reference
tags: [api, infra, infrapulse, eventos, incidentes]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: infra, CPU ao vivo, resumo e incidentes

> **TL;DR:** Rotas: `GET /api/infra`, `GET /api/infra/live`, `GET /api/infra/summary`, `POST /api/events`, `POST /api/events/{id}/resolve`, `GET /api/events`.

## Contexto

Leituras públicas de infra e o registro de incidentes, decisões e notas (`/api/events`). Faz parte da referência da API: índice em [api.md](../api.md).

## Rede e InfraPulse: ao vivo e resumo

### `GET /api/infra/live` (CPU e memória ao vivo)

Leitura pública; sem escrita. O mesmo amostrador de 5 s do tráfego lê `/proc/stat` e `/proc/meminfo` (só arquivo, nenhum comando) e a rota devolve o último ponto:

```json
{"cpu": {"percent": 14.2, "age_s": 3, "window_s": 5.0}, "cpu_state": "ok|stale|unavailable|unknown",
 "mem": {"percent": 41.0, "age_s": 3, "total_bytes": 16700000000, "available_bytes": 9800000000}, "mem_state": "ok|...",
 "sampled_at": "...", "interval_s": 5, "sampler": true}
```

- `cpu.percent` é a média real da janela entre duas leituras consecutivas de `/proc/stat` (100 * (1 - Δocioso/Δtotal), ocioso = idle + iowait), como o btop. Descarta o ponto se Δ total <= 0, contador diminuiu, dt <= 0 ou dt > 15 s. `window_s` é o dt real.
- `mem.percent` = 100 * (1 - MemAvailable / MemTotal).
- Falha de leitura: `*_state: "unavailable"` e o campo `null`; sem ponto fresco (mais de 15 s): `stale` e `null`; amostrador desligado ou recém-iniciado (ou API sem reiniciar: a rota nem existe, 404): `unknown`/`null`. Nunca zero inventado.
- O front usa estes valores no cartão CPU e Memória do dashboard e na aba Host ("média de 5 s"); sem a rota ou com falha, cai no `cpu_percent`/`mem_percent` do coletor `infra`, marcado "média 1 min do coletor / janela curta".

### `GET /api/infra/summary` (InfraPulse)

```json
{"sampled_at": "2026-12-04T14:00:00Z", "items": [
 {"id": "rede", "label": "Rede", "state": "ok", "level": "green", "reason": "2 componente(s) respondendo dentro das faixas",
  "observed_at": "2026-12-04T13:59:40Z", "age_s": 20, "detail_href": "#/infra"},
 {"id": "backup", "label": "Backup", "state": "stale", "level": "unknown", "reason": "coletor backups parado há 4 h", "observed_at": "...", "age_s": 14400, "detail_href": "#/infra"},
 {"id": "bancos", "label": "Bancos", "state": "na", "level": "unknown", "reason": "nenhum banco SQLite registrado", "observed_at": null, "age_s": null, "detail_href": "#/bancos"},
 {"id": "certificados", "label": "Certificados", "state": "na", "level": "unknown", "reason": "nenhum certificado monitorado", "observed_at": null, "age_s": null, "detail_href": "#/infra"},
 {"id": "quotas", "label": "Quotas", "state": "ok", "level": "yellow", "reason": "codex:tokens (monthly) em 75% do limite (aviso a partir de 70%)", "observed_at": "...", "age_s": 300, "detail_href": "#/infra"}]}
```

Sempre seis itens, nesta ordem (o sexto, `cofre`, entrou com a fase 3 do zvault: `na` sem configuração, aviso com o cofre trancado, `failed` com broker ou token indisponível; `detail_href` `#/infra/cofre`). `state`: `ok` (observação fresca), `unknown` (nunca observado), `stale` (dado velho: coletor parado, medição antiga ou relógio voltou), `failed` (coletor falhou) e `na` (não se aplica: sem alvo cadastrado ou sinal desligado na régua). `level` segue o RAG e **nunca é `green` com `state` diferente de `ok`**; `na` é sempre `unknown`. `observed_at`/`age_s`: última observação ok do coletor (na rede, o componente mais velho). Fontes: `rede` (acima), `backup` (pior serviço, régua `backup`), `bancos` (pior banco SQLite, régua `database`; sem banco registrado: `na`), `certificados` (hosts https de links `prod` de projetos não arquivados; **zero alvos = `na`**; senão o menor prazo, régua `cert`) e `quotas` (a pior janela diária/semanal/mensal entre provedores, régua `quota`; `1m` e `30m` são rate limit e ficam de fora, como no RAG).

### Outras mudanças

`GET /api/infra` ganha o bloco `network` (`state`, `level`, `reason`, `observed_at`, `age_s`, `stale`, `targets`, `targets_enabled`, `failing`, `tailscale`). `GET /api/today` ganha `network_alerts` e uma linha em `warnings` ("Rede em vermelho: ...") por componente em vermelho com dado fresco. `server_health` (servido em `/api/agent/context`) ganha `network` e `signals["infra.network"]` e vira `degraded` com rede em vermelho. `POST /api/sync` aceita `collector: "rede"`. A rede **não** entra no RAG por projeto (ver infra-rede.md).

## Infra e incidentes (tarefa 04)


### `GET /api/infra`

Só leitura. Blocos: `host` (último sample do `zlab-dashboard`: `state` ok|stale|indisponível|sem dado, `cpu_percent`, `mem_percent`, `disks`, `uptime_s`, `ts`, `age_s`, `stale`; stale = idade acima de 3x o intervalo de 1 min ou coletor fora de `ok`), `services` (`items`, `down`), `backups` (por serviço: `level`, `value.age_days`, `reason`), `certs` (por host: `days_left` recalculado de `not_after` com a hora atual, `level`), `quotas` (último valor por provider e window: `used`, `limit`, `pct`, `level`), `docker` (último estado do coletor: `total`, `running`, `down`), `deploys` (10 mais recentes: `project`, `ts`, `ref`, `source`, `ok`, `note`, `env` homol|prod, `commit_sha`, `job_id`) e `cofre`. `free_tiers`, `dns` e `terminal_web` vêm como `{"state":"não monitorado"}`; `cofre` como `{"state":"não monitorado","note":"zvault ainda não existe (projeto /data/git/z-one/z-vault)"}`.

Faixas: **configuráveis** (`/api/settings/thresholds`), a mesma régua do RAG dos projetos. Padrões de fábrica: backup <3 dias verde, 3 a 7 amarelo, >7 vermelho (mtime mais de 1 h no futuro: amarelo); cert >14 verde, 7 a 14 amarelo, <7 vermelho (vencido = dias negativos = vermelho); quota <70% verde, 70 a 90% amarelo, >90% vermelho (antes a tela Infra usava 80/90; agora segue [visoes.md](../visoes.md)). Sinal desligado vem como `unknown` com motivo "desligado". Dado de coletor `stale`, `failed` ou nunca executado vira `unknown`, nunca verde.

O coletor `infra` lê `COCKPIT_ZLAB_SNAPSHOT_URL` (padrão `http://127.0.0.1:9087/snapshot`), que só pode apontar para loopback (senão `unavailable`, sem requisição), sem redirecionamento nem proxy, resposta de até 256 KB. Campo inválido (tipo trocado, NaN, Infinity, percentual fora de 0..100) vira NULL; `schema` diferente de 1 gera aviso. Amostras em `infra_samples`, retenção de 30 dias.


### `POST /api/events` (escrita) · `POST /api/events/{id}/resolve` (escrita) · `GET /api/events?open=1&kind=&project=&limit=`

Corpo do POST: `{ "kind": "incident|decision|note|alert", "severity": "info|warning|critical" (padrão info), "body": "1 a 4000 caracteres", "project": "slug opcional" }`; campo extra, valor fora da lista ou corpo maior: 422; projeto inexistente: 404; Exige `editar` em `servidor`. O corpo passa pelo `redact`. `resolve` marca `resolved_at`: id inexistente 404, já resolvido **409**. Incidente aberto conta no `load` até ser resolvido.
