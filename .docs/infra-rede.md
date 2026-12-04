# Infra: rede, certificados e o InfraPulse

Desenho do que alimenta o setor "Infraestrutura" do Hoje e a página "Infra & Quotas". A spec do Hil (`z-cockpit-especificacao.md`): o InfraPulse mostra estado e última observação; desconhecido, desatualizado, falha e não aplicável são estados distintos; **nunca verde para dado antigo ou ausente**.

## Estado e nível (dois eixos)

| Eixo | Valores | Diz |
| --- | --- | --- |
| `state` | `ok` · `unknown` · `stale` · `failed` · `na` | a qualidade da **observação** |
| `level` | `green` · `yellow` · `red` · `unknown` | a **saúde**, pela régua do usuário |

| `state` | Quando |
| --- | --- |
| `ok` | observação fresca (coletor ok e medição dentro de `stale_after_s`) |
| `unknown` | nunca observado (coletor nunca rodou, alvo nunca medido, sem linha) |
| `stale` | dado velho: coletor parado (3x o intervalo), medição mais velha que `stale_after_s`, ou relógio voltou (medição "no futuro", além de 120 s; execução de coletor no futuro, além de 1 h) |
| `failed` | o último ciclo do coletor falhou, ou o retrato do Tailscale veio inválido |
| `na` | não se aplica: sem alvo cadastrado (certificados, bancos) ou sinal desligado na régua |

Regra única, no construtor `pulse_item` (`server/api_infra.py`): `level` nunca é `green` quando `state != ok`, e `na` é sempre `unknown`. Uma sonda caída com dado fresco é `state=ok` e `level=red` (a observação é boa, a saúde não). Dado velho com vermelho por baixo não é "melhorado" para verde: só nunca vira verde.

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

Só atualizar a API com reinício para a rota e o amostrador existirem. Contrato em [api.md](api.md).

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
