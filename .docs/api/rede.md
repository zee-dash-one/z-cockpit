---
id: cockpit.api.rede
title: "API: rede, alvos, tráfego e Turbo Watcher"
summary: "Estado da rede, alvos de sonda, tráfego e Turbo Watcher de 200 ms. Leia ao mexer em `/api/network` ou `/api/infra/traffic|turbo`."
kind: reference
tags: [api, rede, infrapulse, trafego, turbo]
parent: cockpit.api
status: stable
updated: 2026-12-06
---

# API: rede, alvos, tráfego e Turbo Watcher

> **TL;DR:** Rotas: `GET /api/network`, `/api/network/targets` (POST, PATCH, DELETE, check), `GET /api/infra/traffic`, `GET /api/infra/turbo`.

## Contexto

Nenhum handler sonda nem abre conexão; a coleta é do timer. Desenho em [infra-rede.md](../infra-rede.md). Faz parte da referência da API: índice em [api.md](../api.md).

## Rede e InfraPulse (tarefa 15)

Ver [infra-rede.md](../infra-rede.md) (desenho, estados e limites). Nenhum handler sonda, resolve nome, abre conexão ou executa comando: quem mede é o coletor `rede` (60 s), em processo separado. Escrita só do dono humano (agente com token, mesmo com todas as concessões: 403; sem sessão: 401; modo somente leitura: 403). Corpos com `extra="forbid"` e tipos estritos (`port: true` ou `"443"` dão 422).

### `GET /api/network`

```json
{"sampled_at": "2026-12-04T14:00:00Z", "enabled": true, "state": "ok", "level": "green",
 "reason": "2 componente(s) respondendo dentro das faixas", "observed_at": "2026-12-04T13:59:40Z", "age_s": 20,
 "stale": false, "count": 1, "max_targets": 20,
 "collector": {"state": "ok", "age_s": 20, "last_ok_at": "2026-12-04T13:59:40Z", "interval_s": 60},
 "tailscale": {"id": "tailscale", "kind": "tailscale", "label": "Tailscale", "enabled": true, "state": "ok",
   "level": "green", "reason": "Tailscale ativo, 12 de 27 peers online",
   "sample": {"ts": "...", "age_s": 20, "ok": true, "latency_ms": null, "error": null},
   "backend_state": "Running", "self_online": true, "hostname": "z-server-01", "peers_total": 27, "peers_online": 12},
 "targets": [{"id": 1, "kind": "tcp", "label": "Cloudflare", "host": "one.one.one.one", "port": 443, "enabled": true,
   "state": "ok", "level": "green", "reason": "respondeu",
   "sample": {"ts": "...", "age_s": 20, "ok": true, "latency_ms": 18, "error": null},
   "consecutive_failures": 0, "check_pending": false}]}
```

`state` é a qualidade da observação: `ok` (medição fresca), `unknown` (nunca medido), `stale` (mais velha que `stale_after_s`, coletor parado ou relógio voltou) e `failed` (coletor falhou ou retrato inválido). `level` é a saúde (`green|yellow|red|unknown`) e **só é verde com `state=ok`**. **Sem nenhuma sonda ligada o nível geral nunca é verde** (só Tailscale: `state=ok`, `level=unknown`, motivo "nenhuma sonda cadastrada; ..."; Tailscale amarelo/vermelho continua aparecendo). Alvo desligado vem com `enabled=false`, `reason="desligado"` e fica fora do nível geral. `observed_at` e `age_s` são os do componente **mais velho**. Rede desligada na régua: `state="na"`. Do Tailscale só saem `backend_state`, `self_online`, `hostname` do próprio nó e as contagens de peers: nunca IP, chave nem nome de peer.

### `POST /api/network/targets` (escrita, só o dono humano, 201)

Corpo: `{label (1-80), kind: "tcp"|"dns", host, port (inteiro 1-65535; obrigatório em tcp, proibido em dns), enabled=true}`. A validação é só de sintaxe (nenhum `getaddrinfo` no handler): nome RFC 1123 em ASCII ou IP literal; recusa `localhost`, `*.localhost`, loopback, link-local (inclui 169.254.169.254), não especificado, multicast, reservado, escopo `%`, credenciais, esquema, caminho, espaço/controle, último rótulo numérico/hex (`2130706433`, `0x7f000001`) e IP no tipo dns: **422**. Duplicado (tipo, host, porta): **409**; mais de 20 alvos: **409**; banco travado: **503**.

### `PATCH /api/network/targets/{id}` · `DELETE /api/network/targets/{id}` (escrita, só o dono humano)

PATCH aceita `label`, `host`, `port`, `enabled` (o tipo não muda; sem campo: 400). Trocar `host` ou `port` apaga as medições antigas do alvo. DELETE apaga o alvo e as medições dele. Inexistente: 404.

### `POST /api/network/targets/{id}/check` (escrita, 202)

Só grava `collect_requests` (`collector='rede'`, `net_target_id`); o timer executa e a medição aparece no `GET`. Deduplica pedido ainda `requested` (`deduped: true`). Alvo desligado: 422. O check de um alvo não conta como execução do coletor.

### `GET /api/infra/traffic?window=15m|1h|24h|7d` (tráfego de rede)

Leitura pública como as demais GET de infra; sem escrita. `window` fora da lista: 422 (padrão `15m`). Resposta:

```json
{"interfaces": [{"name": "enp2s0", "label": "Física (enp2s0)", "kind": "physical|tailscale|other",
  "points": [{"ts": "2026-12-04T14:00:05Z", "rx_bps": 1200.0, "tx_bps": 300.0}],
  "current": {"rx_bps": 1200.0, "tx_bps": 300.0, "age_s": 3}, "peak": {"rx_bps": 9000.0, "tx_bps": 800.0},
  "state": "ok|stale|unavailable|unknown",
  "band": {"level": "unknown|green|yellow|red", "reason": "sem faixa", "out_warn_mbps": null, "out_danger_mbps": null}}],
 "window": "15m", "sampled_at": "...", "interval_s": 5, "sampler": true}
```

- `rx_bps`/`tx_bps` são **bytes por segundo** (nome do contrato). Só números agregados: nenhum IP, peer ou destino.
- `15m` e `1h` vêm do anel em memória do amostrador (5 s, 720 pontos por interface); `24h` (1 ponto por minuto) e `7d` (1 ponto por 10 min) vêm de `net_traffic` (coletor `trafego`). `interval_s` é o espaçamento esperado dos pontos: o front quebra a linha quando o intervalo entre pontos passa de 3x isso (lacuna).
- Contador que diminui (reinício) ou intervalo anormal descarta o ponto; falha de leitura é ponto ausente e `state: "unavailable"`, nunca zero. `unknown`: amostrador não rodando ou sem leitura ainda (API recém-iniciada ou sem reiniciar após o deploy); `stale`: último ponto com mais de 15 s.
- `band`: faixa opcional do usuário (`traffic.out_warn_mbps`/`out_danger_mbps`, em Mbps, ausentes por padrão = `sem faixa`, neutro). Só a interface física é avaliada, só informa (não entra no Hoje nem no RAG).

`GET/PUT /api/settings/traffic_interfaces`: lista de interfaces (`{"interfaces": [...]}`; até 8 nomes `[a-z0-9_.-]{1,15}`, fora `lo`, `docker0`, `br-*`, `veth*`; 422 se inválida). Sem valor salvo vale o padrão (interface física com `/sys/class/net/<if>/device` e `tailscale0`); nomes que não existem no host são ignorados. PUT: só o dono humano. Chave `traffic_interfaces` em `ui_settings`. O coletor `trafego` aceita `POST /api/sync` com `collector: "trafego"`.

### `GET /api/infra/turbo` (Turbo Watcher, 200 ms sob demanda)

Leitura pública como as demais `GET /api/infra/*`; sem escrita, sem banco. `?since=<ts em ms>` (opcional, exclusivo; `nan`, `inf`, negativo e texto dão 422) devolve só os pontos novos (no máximo 1500). Cada chamada liga ou renova a **concessão de 15 s** do amostrador rápido; sem chamadas ele dorme (nenhuma leitura de /sys ou /proc). Várias abas compartilham o mesmo amostrador e o mesmo anel (1500 pontos = 5 min, separado do anel de 5 s). Limite por IP (balde de fichas, 20 chamadas/s, rajada de 40): acima disso, `429` com `Retry-After: 1`.

Resposta compacta em colunas (alinhadas ao `ts`):

```json
{"status": "ok|warming|off", "interval_s": 0.2, "lease_s": 15.0, "now": 1796422916170,
 "interfaces": [{"name": "enp2s0", "kind": "physical", "label": "Física (enp2s0)"}],
 "state": {"ifaces": {"enp2s0": "ok|unavailable"}, "cpu": "ok|unavailable", "mem": "ok|unavailable"},
 "cols": {"ts": [1796422917173, 1796422917373], "rx": {"enp2s0": [7244.9, 9769.3]}, "tx": {"enp2s0": [14351.2, 5604.2]},
          "cpu": [9.3, null], "mem": [47.8, 47.8]}}
```

- `ts` em milissegundos (época); `rx`/`tx` em bytes por segundo, taxa entre duas leituras vizinhas de 200 ms.
- `cpu` é a média de uma **janela deslizante de 1 s** (diferença de `/proc/stat` entre a leitura atual e a de ~1 s atrás), publicada a cada 200 ms. A média de uma janela de 200 ms é ruidosa (o defeito 92 % vs 14 % do btop no zlab-dashboard). Janela ainda não cheia (< 0,75 s), delta zero ou contador que diminuiu = `null`. `mem` é lida a cada 200 ms.
- `null` = lacuna real (leitura falhou, contador reiniciou): nunca zero inventado. Dois pontos a mais de 3 intervalos (600 ms) de distância nunca são ligados nem interpolados.
- `warming`: ainda sem ponto fresco (primeira chamada); `off`: amostrador desligado. API sem reiniciar: 404.
- Custo medido (30 s, 5 chamadas/s, conexão persistente, corpo incremental de ~440 B): ver [infra-rede.md](../infra-rede.md).
