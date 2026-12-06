---
id: cockpit.infra-rede.rede
title: "Infra: coletor de rede, régua e RAG"
summary: "Coletor `rede` (Tailscale e sondas tcp/dns), a régua `network` do usuário e onde a rede entra no RAG. Leia ao mexer no coletor de rede, nas sondas ou na decisão de alertas do servidor."
kind: reference
tags: [infra, rede, tailscale, sondas, coletor]
parent: cockpit.infra-rede
status: stable
updated: 2026-12-06
---

# Infra: rede

## Contexto

**TL;DR:** o coletor `rede` (60 s) lê o retrato do Tailscale e roda só as sondas que o dono cadastrou; a régua é do usuário; a rede é sinal do servidor e não entra na Operação dos projetos. Ver [coletor](#coletor-rede-60-s-servercollectorsredepy), [régua](#régua-do-usuário-network-em-cockpitconfig-ou-put-apisettingsthresholds) e [RAG](#onde-a-rede-entra-no-rag). Estados em [estado.md](estado.md).

## Rede

### Coletor `rede` (60 s, `server/collectors/rede.py`)

- **Tailscale.** `deploy/bin/host-snapshot.sh` (root, timer de 1 min) roda `tailscale status --json` como melchior e passa por um filtro `jq` **no pipe**: o JSON bruto (IPs, chaves de nó, nomes de peers) nunca toca o disco. Sai `tailscale.json` com só `backend_state`, `self_online`, `hostname` do próprio nó, `peers_total` e `peers_online`. O coletor lê com `read_snapshot` (recusa symlink, arquivo grande e retrato com mais de 5 min) e **valida de novo** cada campo (enum, regex, inteiros de verdade, online <= total); o que não passa vira linha `ok=0` ("retrato inválido", `state=failed`). Retrato ausente ou velho não gera linha: o dado envelhece e vira `stale`.
- **Sondas de saída**, só as que o dono cadastrou (`net_targets`; nada fixo no código):
  - `tcp`: resolve o nome uma vez, recusa se **qualquer** endereço for loopback/link-local/reservado (DNS rebinding), conecta no IP já validado (sem nova resolução), mede só o tempo do connect e fecha. Não envia nada. Timeout de 3 s.
  - `dns`: resolve o nome e mede o tempo (3 s). Resposta que não seja lista de 1 a 64 IPs válidos é erro ("DNS que devolve lixo").
  - Cada sonda roda numa thread daemon com teto (8 s por alvo, 30 s no total; o executor corta o coletor em 60 s); `getaddrinfo` não tem timeout próprio, por isso a resolução também é limitada por thread. As sondas rodam em paralelo.
  - O erro gravado é uma **categoria fixa** (`conexão recusada`, `tempo esgotado`, `sem rota`, `nome não resolve`...), nunca o texto da exceção: nenhum IP resolvido vai para o banco, para a API ou para o log.
- Cada medição vira uma linha de `net_samples` (retenção: 30 dias; depois uma por dia por alvo até 1 ano). Duas medições do mesmo alvo no mesmo segundo (check e ciclo) viram uma só.
- Coletor `unavailable` (sem alvos e sem retrato) é gravado como falha: aparece `failed` em `/api/collect/status`.

### Régua do usuário (`network`, em `/cockpit/config/` ou `PUT /api/settings/thresholds`)

| Campo | Padrão | Efeito |
| --- | --- | --- |
| `latency_warn_ms` | 300 | latência da última medição boa: amarelo a partir daqui |
| `latency_danger_ms` | 2500 | vermelho acima (máximo 3000: a sonda desiste em 3 s) |
| `warn_failures` | 1 | falhas seguidas de uma sonda: amarelo |
| `danger_failures` | 3 | falhas seguidas: vermelho |
| `stale_after_s` | 300 | medição mais velha que isso é `stale` (mínimo 120) |

Aviso precisa ser menor que perigo (422). Nada de "peers online em %": peer offline é normal (celular, notebook), então não há faixa para isso; as contagens aparecem só como informação. **Sem nenhuma sonda ligada, o nível geral da rede nunca é verde** (spec: rede ausente ou sem alvos é `unknown`/`na`): só com Tailscale saudável o item `rede` vem `state=ok`, `level=unknown`, motivo "nenhuma sonda cadastrada; ..." (é o que aparece logo depois do deploy, até o Hil cadastrar alvos); Tailscale amarelo ou vermelho continua aparecendo. Tailscale: `Running` com nó online é verde; `Starting` amarelo; qualquer outro estado ou nó offline, vermelho.

### Onde a rede entra no RAG

Decisão (revisável pelo Hil): a rede é sinal do **servidor** (`infra.network`), sem projeto, como a cota; mas, diferente da cota, **não** entra na Operação de cada projeto, porque uma sonda que o dono apontou para qualquer destino derrubaria todos os projetos ativos por um motivo que não é deles. O critério é o do `db.health`: o sinal vale para quem ele mede. Vai para o Hoje (`network_alerts` e uma linha em `warnings`) e para o `server_health` (`degraded`; servido em `/api/agent/context`, com o sinal exposto como `signals["infra.network"]`), e só quando está vermelho **com dado fresco**; `unknown`/`stale`/`na` nunca alertam nem pintam verde. Para ligar à Operação dos projetos depois: somar `derive.network_signal` em `derive_project` (mesmo ponto onde entra `ctx["quota"]`).
