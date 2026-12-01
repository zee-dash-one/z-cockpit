# 02 — Coletores e RAG

**Objetivo:** o cockpit passa a se atualizar sozinho.

## Escopo

- Coletores em `server/collectors/`, um por arquivo, idempotentes:
  `git`, `http`, `tls`, `docker`, `todo`, `adr`, `quotas`, `backups`, `notificacoes`
- Unidade `z-cockpit-collect.timer` (1–10 min por coletor), usuário `zcockpit`, saída liberada
- Execução dos pedidos de `collect_requests` gravados por `/api/sync` e `/api/databases/{id}/check`
- Módulo de derivação: `Operação`, `Momentum`, `RAG`, `load`
- Histerese de 3 falhas para derrubar status
- Selo `stale` por bloco, com idade
- Retenção: `checks` 30d, `agent_runs` 90d, resto conforme modelo

## Fora

- alerta ativo (só exibição)
- coletores de 9router, free tiers, DNS, terminal web e drift de `.env` ("não monitorado")

## Verificação

- [ ] projeto com 3 falhas seguidas fica vermelho; com 1, não
- [ ] coletor parado aparece como `stale`, nunca como verde
- [ ] `.todo/*.md` conta checkboxes abertos corretamente
- [ ] `agent-control.sh status` e `rate-limiter.sh status` viram linhas em `quotas`
- [ ] coletor não faz mais de 1 req/min por URL
- [ ] `POST /api/sync` só grava `collect_requests`; o timer executa e registra `done`/`failed`
