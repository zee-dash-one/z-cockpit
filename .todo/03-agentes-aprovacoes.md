# 03 — Agentes e aprovações

**Objetivo:** ver o que os agentes fizeram e aprovar o que precisa de você.

## Escopo

- Tabela `jobs` em uso: `requested → approved → running → done|failed`, expira em 24h
- `server/runner.py` separado do HTTP, com allowlist e timeout por `kind`
- Token de produtor em `/opt/data/z-cockpit/producer.token`
- Wrapper em volta de `agent-fallback.sh` que grava `agent_runs`
- Visão **Agentes**: execuções, falhas, fila, quota (9router: "não monitorado")
- Modelos fixos de job no servidor: `GET /api/job-templates` e `POST /api/jobs/from-template` (só o id do modelo)
- Aprovação na tela: `POST /api/jobs/{id}/approve|reject`, só pelo `melchior` (autenticação pendente; ver `.docs/seguranca.md`)
- Confirmação dupla para `deploy` e `restart_service`

## Fora

- execução de comando arbitrário
- fila de aprovação fora do cockpit

## Verificação

- [x] nenhuma rota HTTP executa comando (test_no_http_route_executes_a_command)
- [x] aprovar job executa **uma vez**, com `log_path` e `event` (test_approve_runs_once_with_log_path_and_event; red: test_two_runners_never_run_the_same_job, test_concurrent_approve_exactly_one_wins)
- [x] job recusado com `kind` fora da allowlist retorna 422 (test_kind_outside_allowlist_is_422)
- [x] `from-template` com qualquer campo além de `template_id` retorna 400; job criado fica `requested` (test_from_template_any_extra_or_bad_shape_is_400_and_creates_nothing, test_from_template_creates_requested)
- [x] `agent_runs` registra quota antes/depois (test_agent_runs_records_quota_before_and_after)
- [x] job sem aprovação vira `expired` em 24h (test_requested_expires_after_24h_on_read_and_in_runner)
