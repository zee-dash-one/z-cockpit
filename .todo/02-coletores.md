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

- [x] projeto com 3 falhas seguidas fica vermelho; com 1, não — `test_three_consecutive_failures_is_red`, `test_one_failure_is_yellow_not_red`
- [x] coletor parado aparece como `stale`, nunca como verde — `test_stalled_collector_is_stale_and_signal_never_green`
- [x] `.todo/*.md` conta checkboxes abertos corretamente — `test_todo_counts_open_and_done` (+ cerca de código, 1 MB, symlink nos vermelhos)
- [x] `agent-control.sh status` e `rate-limiter.sh status` viram linhas em `quotas` — `test_quota_output_becomes_rows`
- [x] coletor não faz mais de 1 req/min por URL — `test_http_max_one_request_per_minute_per_url`
- [x] `POST /api/sync` só grava `collect_requests`; o timer executa e registra `done`/`failed` — `test_sync_only_writes_request_then_collector_marks_done`, `test_request_for_failing_collector_is_failed` (a unidade systemd está em `deploy/systemd/`, instalação pendente do "sim" do Hil)
