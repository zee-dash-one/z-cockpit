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

- [ ] nenhuma rota HTTP executa comando
- [ ] aprovar job executa **uma vez**, com `log_path` e `event`
- [ ] job recusado com `kind` fora da allowlist retorna 422
- [ ] `from-template` com qualquer campo além de `template_id` retorna 400; job criado fica `requested`
- [ ] `agent_runs` registra quota antes/depois
- [ ] job sem aprovação vira `expired` em 24h
