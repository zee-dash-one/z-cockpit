# 09 — Rotinas, regras e alertas (arquitetura v2)

**Status:** desenho proposto em 05/12/2026, nada implementado. **Substitui** o plano de 01/12/2026 (agendamento só do z-cron; a lista antiga de passos foi descartada). Desenho completo: [.docs/agendamento.md](../.docs/agendamento.md).

**Pedido do Hil (05/12/2026):** um sistema central, com regras que ele escolhe, que todos os agentes seguem e que gera notificações como uma pipe. Pode reescrever e descartar o que existe, desde que a arquitetura nova seja limpa e funcional.

## Fases (cada uma termina com testes blue e red e commit; opus no núcleo e nos alertas, sonnet na tela)

- [ ] 1. Núcleo: `routines`, `routine_runs`, `pipeline_events`, `tick` de 1 min, portão (`janela`, `uma_por_vez`, `limite_dia`, `aprovacao`).
- [ ] 2. Alertas: `alerts` novo, `notify_rules`, dedupe, transição aberto/resolvido, sininho.
- [ ] 3. Tela: Rotinas, Regras, Alertas, Canais.
- [ ] 4. Primeira rotina `despachar_tarefas` (substitui o `task_cron` do plano 40; o timer dele **não** deve ser ligado).
- [ ] 5. Migração: reset de cotas e timers do cockpit, um a um, com o "sim" do Hil antes de remover qualquer agendamento antigo.
- [ ] 6. Canais externos (Telegram e outros que o Hil escolher).
- [ ] 7. Timers de outros projetos (`cubu-*`, `price-monitor-*`, `zlab-*`): só se o Hil quiser.

## Aprovações

- Dadas em 01/12/2026 e ainda valem para o dia da troca: mudar a origem de `/api/opencode/` no nginx para o cockpit e desativar `opencode-notify-api` com a remoção do crontab.
- Pendentes: canais externos desejados; prazo padrão de timeout; reavisar rotina pausada; retenção de `pipeline_events`.
