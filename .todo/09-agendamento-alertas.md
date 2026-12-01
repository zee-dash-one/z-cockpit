# 09 — Agendamento e alertas no cockpit

**Objetivo:** o cockpit agenda todas as execuções do z-cron (servidor, MALICE e SIX) e substitui o sininho e a API de alertas do z-cron.

**Desenho:** [.docs/agendamento.md](../.docs/agendamento.md).

**Depende de:** tarefa 01 (API no ar) e tarefa 03 (runner).

## Passos

- [x] Tabelas `schedules` e `alerts` no schema.
- [ ] Inventário conferido: confirmar a lista de `schedules` com o Hil antes de remover qualquer agendamento (a lista é a única aprovação pendente para a troca).
- [ ] Runner do cockpit dispara os scripts do z-cron e grava em `agent_runs`.
- [ ] Alertas gravados em `alerts` a partir das falhas do z-cron.
- [ ] Sininho do portal lê `GET /api/alerts` do cockpit (muda `/api/opencode/`: precisa de aprovação).
- [ ] Troca direta: remover as linhas do crontab e desativar `opencode-notify-api`, no mesmo dia, com aprovação.
- [ ] Confirmar o primeiro disparo de cada agendamento pelo cockpit.

## Aprovações e pendências

- Aprovado pelo Hil: mudar a origem de `/api/opencode/` para o cockpit, e remover crontab e `opencode-notify-api`, no dia da troca.
- Aprovado: os timers de `price-monitor-*`, `zlab-explorer` e `cubu-*` entram no escopo.
- Pendente: confirmar a lista de `schedules` com o Hil antes de remover qualquer agendamento.
- Pendente: os testes `teste-cron-*` são descartados? (recomendado: sim)

## Verificação

- [ ] cada agendamento listado em `schedules` roda uma vez pelo cockpit e grava `agent_runs`
- [ ] falha de um agendamento cria um alerta visível no sininho
- [ ] nenhum alerta antigo aparece no sininho após a troca
- [ ] nenhum agendamento deixou de rodar entre o crontab e o cockpit
