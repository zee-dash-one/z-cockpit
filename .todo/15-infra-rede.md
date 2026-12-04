# 15 — Infra: rede, certificados e InfraPulse (backend)

**Objetivo:** dar ao setor "Infraestrutura" do Hoje e à página "Infra & Quotas" as APIs com estado e última observação. Desenho em [infra-rede.md](../.docs/infra-rede.md). O front é outro passo.

## Escopo

- [x] tabelas `net_targets` e `net_samples` (+ `collect_requests.net_target_id`), migração idempotente
- [x] coletor `rede` (60 s): Tailscale (retrato reduzido do host) e sondas tcp/dns do dono, com timeout e SSRF
- [x] régua `network` (`/api/settings/thresholds` e `web/config/index.html`)
- [x] `GET /api/network`, `POST/PATCH/DELETE /api/network/targets`, `POST .../check` (só o dono humano)
- [x] `GET /api/infra/summary` (InfraPulse: rede, backup, bancos, certificados, quotas) e bloco `network` no `/api/infra`
- [x] rede no Hoje (`network_alerts`) e no `server_health`; fora do RAG por projeto (decisão)
- [x] retenção de `net_samples`
- [x] `python -m server.linkreg` para cadastrar links de projeto (certificados e uptime)
- [x] testes azuis e vermelhos (`tests/blue/test_network_blue.py`, `tests/red/test_network_attack.py`)

## Deploy (feito pelo Hil)

Ordem segura (o timer de coletores roda o código de `/opt/z-cockpit/app` e **não migra**: com o código novo e o banco velho, o ciclo falha em `net_samples` até a migração rodar):

- [ ] `systemctl stop z-cockpit-collect.timer`
- [ ] copiar o código para `/opt/z-cockpit/app` e reiniciar `z-cockpit.service` (a migração roda na subida)
- [ ] instalar `deploy/bin/host-snapshot.sh` em `/opt/z-cockpit/bin/host-snapshot.sh` e rodar `systemctl start z-cockpit-host-snapshot.service` uma vez (a unidade tem `ProtectHome=read-only`, `PrivateTmp`: conferir que o `tailscale status` como melchior ainda alcança o socket do tailscaled)
- [ ] conferir `jq 'keys' /opt/data/z-cockpit/host/tailscale.json` (6 chaves: `backend_state`, `hostname`, `peers_online`, `peers_total`, `self_online`, `v`) e que não há IP nem nome de peer
- [ ] `systemctl start z-cockpit-collect.timer`
- [ ] cadastrar os alvos reais (com o Hil) por `POST /api/network/targets` com sessão do dono; até lá a rede aparece `unknown` ("nenhuma sonda cadastrada")
- [ ] cadastrar links https de produção com `python -m server.linkreg add` (decisão do Hil; liga também o uptime)
- [ ] ajustar a régua `network` em `/cockpit/config/` se os padrões não servirem

## Pendências e decisões do Hil

- Rota HTTP para cadastrar links de projeto (hoje só a CLI): ver proposta em infra-rede.md.
- Ligar a rede à Operação dos projetos ativos (hoje só servidor/Hoje).
- Índice de tarefas em `.todo/README.md` e `AGENTS.md` ainda não lista a 15 (arquivos fora do escopo desta tarefa).
