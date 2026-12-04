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

- [ ] instalar `deploy/bin/host-snapshot.sh` em `/opt/z-cockpit/...` (onde a unidade `z-cockpit-host-snapshot.service` aponta) e rodar a unidade uma vez; conferir `/opt/data/z-cockpit/host/tailscale.json` (6 chaves, sem IP)
- [ ] atualizar `/opt/z-cockpit/app` e reiniciar `z-cockpit.service` (a migração roda na subida)
- [ ] cadastrar os alvos reais (com o Hil) por `POST /api/network/targets` com sessão do dono
- [ ] cadastrar links https de produção com `python -m server.linkreg add` (decisão do Hil)
- [ ] ajustar a régua `network` em `/cockpit/config/` se os padrões não servirem

## Pendências e decisões do Hil

- Rota HTTP para cadastrar links de projeto (hoje só a CLI): ver proposta em infra-rede.md.
- Ligar a rede à Operação dos projetos ativos (hoje só servidor/Hoje).
- Índice de tarefas em `.todo/README.md` e `AGENTS.md` ainda não lista a 15 (arquivos fora do escopo desta tarefa).
