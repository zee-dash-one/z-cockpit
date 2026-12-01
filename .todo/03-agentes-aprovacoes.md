# 03 — Agentes e aprovações

**Objetivo:** ver o que os agentes fizeram e aprovar o que precisa de você.

## Escopo

- Tabela `jobs` em uso: `requested → approved → running → done|failed`, expira em 24h
- `server/runner.py` separado do HTTP, com allowlist e timeout por `kind`
- Token de produtor em `/opt/data/z-cockpit/producer.token`
- Wrapper em volta de `agent-fallback.sh` que grava `agent_runs`
- Visão **Agentes**: execuções, falhas, fila, quota, latência do 9router
- Aprovação na tela: `POST /api/jobs/{id}/approve|reject`
- Confirmação dupla para `deploy` e `restart_service`

## Fora

- execução de comando arbitrário
- fila de aprovação fora do cockpit

## Verificação

- [ ] nenhuma rota HTTP executa comando
- [ ] aprovar job executa **uma vez**, com `log_path` e `event`
- [ ] job recusado com `kind` fora da allowlist retorna 422
- [ ] `agent_runs` registra quota antes/depois
- [ ] job sem aprovação vira `expired` em 24h
