# 09 — Rotinas, regras e alertas (arquitetura v2)

**Status:** fase 1 feita em 05/12/2026 (núcleo, portão completo, tentativas, concorrência global; ação
`despachar_tarefas` pronta). Nada instalado: o timer `z-cockpit-tick` e a primeira rotina exigem o "sim" do Hil. **Substitui** o plano de 01/12/2026 (agendamento só do z-cron; a lista antiga de passos foi descartada). Desenho completo: [.docs/agendamento.md](../.docs/agendamento.md).

**Pedido do Hil (05/12/2026):** um sistema central, com regras que ele escolhe, que todos os agentes seguem e que gera notificações como uma pipe. Pode reescrever e descartar o que existe, desde que a arquitetura nova seja limpa e funcional.

## Fases (cada uma termina com testes blue e red e commit; opus no núcleo e nos alertas, sonnet na tela)

- [x] 1. Núcleo: `routines`, `routine_runs`, `pipeline_events`, `gate_rules`, `routine_settings`, `tick` de 1 min, portão com as 8 regras (`janela`, `uma_por_vez`, `limite_dia`, `aprovacao`, `recursos`, `pausa_por_falha`, `sensivel`, `so_avisar`), tentativas e concorrência global (05/12/2026). Decisões em `.docs/agendamento.md` (Implementação da fase 1).
- [ ] 2. Alertas (mínimo): `alerts` novo, `channels`, `deliveries`, transição aberto/resolvido, sininho; falha de rotina abre alerta. Catálogo e valores propostos em `.docs/agendamento.md` (Hil decidiu refinar em 05/12/2026).
- [ ] 3. Telas: **Rotinas** (gestão de crons) e **Notificações** (alertas, canais, regras de aviso), com CRUD.
- [ ] 4. Primeira rotina `despachar_tarefas`: **ação pronta e testada** (o `task_cron` foi removido, unidades `z-cockpit-task-cron.*` também). Falta o "sim" do Hil para instalar o timer `z-cockpit-tick` e criar a rotina.
- [ ] 5. Migração: reset de cotas e timers do cockpit, um a um, com o "sim" do Hil antes de remover qualquer agendamento antigo.
- [ ] 6. Canais externos (Telegram e outros que o Hil escolher).
- [ ] 7. Timers de outros projetos (`cubu-*`, `price-monitor-*`, `zlab-*`): só se o Hil quiser.

## Aprovações

- Dadas em 01/12/2026 e ainda valem para o dia da troca: mudar a origem de `/api/opencode/` no nginx para o cockpit e desativar `opencode-notify-api` com a remoção do crontab.
- Decidido em 05/12/2026: canais sininho, Telegram e e-mail; retenção de 90 dias (alertas até dispensar); canais por regra de aviso, não por tarefa; falhas e tentativas conforme o desenho.
- Catálogo de alertas e rotinas aprovado (05/12/2026); valores de severidade, reaviso, escalada e silêncio estão como proposta.
- Decidido (05/12/2026): sem escalada entre canais; timeout padrão 30 min sem batimento; cuidado com recursos (concorrência global, regra `recursos`, `CPUQuota`/`MemoryMax`); script fixo no lugar de agente quando possível; rotina de git reage a `git.main_changed`, sem `fetch` automático.
- Decidido (05/12/2026): silêncio do Telegram das 22h às 6h (só `critico` passa); resumo diário às 7h; ambos configuráveis.
- Pendentes: nenhum que bloqueie a fase 1.
