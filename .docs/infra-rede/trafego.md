---
id: cockpit.infra-rede.trafego
title: "Infra: tráfego, CPU e Turbo"
summary: "Amostrador de tráfego, CPU e memória (5 s), coletor `trafego` e o amostrador Turbo de 200 ms sob demanda, com custos medidos. Leia ao mexer em gráficos ao vivo ou nesses amostradores."
kind: reference
tags: [infra, trafego, turbo, amostrador, cpu]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-06
---

# Infra: tráfego e Turbo

## Contexto

**TL;DR:** só contadores agregados de `/sys` e `/proc` (nenhum IP). O [tráfego](#tráfego-entrada-e-saída) é amostrado a 5 s no processo da API; o [Turbo](#turbo-amostrador-de-200-ms-sob-demanda) a 200 ms enquanto houver concessão de 15 s. Contrato em [api.md](../api.md).

## Tráfego (entrada e saída)

Só contadores agregados de bytes de `/sys/class/net/<if>/statistics/{rx,tx}_bytes` (ler arquivo de /sys não é executar comando). Nenhum IP, nome de peer ou destino. Interfaces: padrão = a física (com `device`) e `tailscale0`; ignora `lo`, `docker0`, `br-*`, `veth*`; lista em `ui_settings` (`traffic_interfaces`), nomes validados por `^[a-z0-9_.-]{1,15}$` e só os que existem.

- **Amostrador (5 s, no processo da API).** Thread iniciada no lifespan e parada no shutdown (`server/traffic.py`); anel de 720 pontos por interface (1 h). Custo: 4 leituras de arquivo minúsculo por tick com 2 interfaces e cerca de 60 KB de memória; nada em disco. `COCKPIT_TRAFFIC_SAMPLER=0` desliga. Um processo da API só (com vários workers cada um teria o próprio anel). Reiniciar a API zera o anel (o gráfico de 15 min/1 h recomeça); o histórico longo não se perde.
- **CPU e memória (mesmo amostrador).** A cada tick o amostrador também lê `/proc/stat` e `/proc/meminfo` (2 leituras de arquivo a mais) e guarda o último ponto de CPU (anel de 720 pontos) e de memória; ver `GET /api/infra/live` em api.md. Motivo: o `cpu_percent` do coletor `infra` (zlab-dashboard) usa uma janela de 0,2 s que pega o próprio coletor Python do cockpit (92% contra 14% no btop). O coletor `infra` antigo continua gravando a janela curta em `infra_samples` até decidirmos trocá-lo. O histórico antigo de `infra_samples` foi zerado pelo Hil em 04/12/2026 (backup em `/opt/data/z-cockpit/backups/cockpit-antes-reset-cpu.db`).
- **Taxa** = diferença / dt. Contador que diminui descarta o ponto (sem pico falso); dt <= 0 ou > 3x o intervalo vira lacuna; falha de leitura é ponto ausente e estado `unavailable`, nunca zero.
- **Coletor `trafego` (60 s, timer).** Grava `net_traffic` (`iface`, `ts`, `rx_bytes`, `tx_bytes`); retenção de 30 dias. A rota calcula as taxas entre linhas vizinhas (mesmas regras) e agrega: 24 h por minuto, 7 d em baldes de 10 min.
- **Faixa do usuário (opcional).** `traffic.out_warn_mbps` / `out_danger_mbps` em megabits por segundo; ausentes por padrão (sem faixa, neutro). Vale só para a saída da interface física, aparece na aba Rede e não alimenta alerta do Hoje.
- Depende de reiniciar a API: a rota e o amostrador (sem reinício a rota dá 404 e o front mostra "Tráfego ainda não disponível no servidor"). A tabela nasce na migração da subida, e o coletor `trafego` entra no próximo ciclo do timer após o deploy do código.

## Turbo (amostrador de 200 ms sob demanda)

`server/turbo.py`: thread própria, **dormindo num `Event` sem concessão** (custo zero). `GET /api/infra/turbo` renova uma concessão de 15 s; enquanto ela vale, a thread lê `/sys/class/net/<if>/statistics`, `/proc/stat` e `/proc/meminfo` a cada 200 ms e guarda 1500 pontos (5 min) em memória. Reusa as validações de `traffic.py` (regex de nome, `rate`, `cpu_rate`, descarte de reset de contador, dt anormal, delta zero de CPU). Ao acordar, a linha de base é refeita.

- **Tráfego**: taxa entre duas leituras vizinhas de 200 ms (quantizada pelos pacotes, mas real). **CPU**: janela deslizante de 1 s (leitura atual contra a de ~1 s atrás; janela < 0,75 s, delta zero e contador que diminuiu viram lacuna), publicada a cada 200 ms: evita o ruído de janelas de 200 ms. **Memória**: lida a cada tick.
- **Abuso**: o amostrador é um só (concessão compartilhada, nenhum cliente força mais de um). Balde de fichas por IP (`X-Real-IP` ou o endereço do socket): 20/s, rajada de 40, máximo de 256 chaves; `429` acima disso. `since` hostil dá 422 ou resposta vazia.
- **Transporte**: polling a 5 chamadas/s, corpo incremental em colunas (~440 B). Medido com a API temporária (127.0.0.1:9191, conexão persistente, 30 s): latência p50 5,7 ms, p95 7,1 ms, máx 7,6 ms; CPU do processo da API 3,4 % de um núcleo (amostrador de 200 ms + 5 chamadas/s). Via nginx (HTTPS) uma rota equivalente custa ~1,6 ms a mais (p50 7,2 ms contra 5,6 ms direto). Sem concessão (lease vencido) o processo ficou em ~0,2 % de um núcleo (só o amostrador normal de 5 s). No navegador (Chromium headless, 4 canvases, 2x), custo de quadro em JavaScript: escala de 30 s média 0,66 ms, p95 1,0 ms, máx 2,8 ms; escala de 5 min com o anel cheio (1500 pontos) média 1,82 ms, p95 2,6 ms, máx 9,2 ms (orçamento de 16 ms). Nunca mais de 1 pedido em voo. Sobrecarga irrelevante: **fica o polling**, sem SSE nem long-poll.

Só atualizar a API com reinício para a rota e o amostrador existirem. Contrato em [api.md](../api.md).
