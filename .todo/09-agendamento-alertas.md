# 09 — Rotinas, regras e alertas (arquitetura v2)

**Status:** fase 1 feita em 05/12/2026 (núcleo, portão completo, tentativas, concorrência global; ação
`despachar_tarefas` pronta). Nada instalado: o timer `z-cockpit-tick` e a primeira rotina exigem o "sim" do Hil. **Substitui** o plano de 01/12/2026 (agendamento só do z-cron; a lista antiga de passos foi descartada). Desenho completo: [.docs/agendamento.md](../.docs/agendamento.md).

**Pedido do Hil (05/12/2026):** um sistema central, com regras que ele escolhe, que todos os agentes seguem e que gera notificações como uma pipe. Pode reescrever e descartar o que existe, desde que a arquitetura nova seja limpa e funcional.

## Fases (cada uma termina com testes blue e red e commit; opus no núcleo e nos alertas, sonnet na tela)

- [x] 1. Núcleo: `routines`, `routine_runs`, `pipeline_events`, `gate_rules`, `routine_settings`, `tick` de 1 min, portão com as 8 regras (`janela`, `uma_por_vez`, `limite_dia`, `aprovacao`, `recursos`, `pausa_por_falha`, `sensivel`, `so_avisar`), tentativas e concorrência global (05/12/2026). Decisões em `.docs/agendamento.md` (Implementação da fase 1).
- [x] 2. Alertas (servidor, 05/12/2026): `alerts`, `channels` (sininho fixo), `deliveries`, `notify_rules`, `alert_settings`, `engine_state`; motor por transição com dedupe, reaviso configurável sem escalada, silêncio noturno e temporário (até 24 h), 12 detectores do catálogo, resumo diário (ação `resumo_diario`), passo de entrega `server.notify` com transporte injetável, rotas (escrita só do hil local, inclusive Ciente), retenção de 90 dias, `GET /api/routines/status`. Decisões e o que não foi implementado em `.docs/agendamento.md` (Implementação da fase 2).
- [x] 2b. Lacunas das fases 1 e 2 (servidor, 06/12/2026): `so_avisar` com severidade gera o alerta `rotina.aviso`; comando de operador `server.routines_cli seed-examples|remove-examples` (3 exemplos, não rodado em produção); régua única de cota (`thresholds.quota`; `quota_faixa` saiu); sinal `disk` na régua e alerta "disco enchendo"; runner grava `deploys` (projeto, ambiente, commit) a partir do alvo na forma objeto; coletor git grava o commit da main; alertas "main à frente de prod" (info) e "deploy sem backup recente"; guarda no conftest contra o banco de produção. Decisões em `.docs/agendamento.md` (Lacunas fechadas).
- [ ] 3. Telas: **Rotinas** (gestão de crons) e **Notificações** (alertas, canais, regras de aviso), com CRUD.
- [ ] 4. Primeira rotina `despachar_tarefas`: **ação pronta e testada** (o `task_cron` foi removido, unidades `z-cockpit-task-cron.*` também). Falta o "sim" do Hil para instalar o timer `z-cockpit-tick` e criar a rotina.
- [ ] 5. Migração: reset de cotas e timers do cockpit, um a um, com o "sim" do Hil antes de remover qualquer agendamento antigo.
- [ ] 6. Canais externos: adaptadores Telegram e e-mail **prontos** (fase 2; nascem desligados). Falta o "sim" do Hil para instalar o timer `z-cockpit-notify`, gravar os segredos no cofre e cadastrar/ligar os canais.
- [ ] 7. Timers de outros projetos (`cubu-*`, `price-monitor-*`, `zlab-*`): só se o Hil quiser.

## Aprovações

- Dadas em 01/12/2026 e ainda valem para o dia da troca: mudar a origem de `/api/opencode/` no nginx para o cockpit e desativar `opencode-notify-api` com a remoção do crontab.
- Decidido em 05/12/2026: canais sininho, Telegram e e-mail; retenção de 90 dias (alertas até dispensar); canais por regra de aviso, não por tarefa; falhas e tentativas conforme o desenho.
- Catálogo de alertas e rotinas aprovado (05/12/2026); valores de severidade, reaviso, escalada e silêncio estão como proposta.
- Decidido (05/12/2026): sem escalada entre canais; timeout padrão 30 min sem batimento; cuidado com recursos (concorrência global, regra `recursos`, `CPUQuota`/`MemoryMax`); script fixo no lugar de agente quando possível; rotina de git reage a `git.main_changed`, sem `fetch` automático.
- Decidido (05/12/2026): silêncio do Telegram das 22h às 6h (só `critico` passa); resumo diário às 7h; ambos configuráveis.
- Pendentes: nenhum que bloqueie a fase 1.
- Pendentes da fase 2: nomes das contas do OpenRouter e o coletor por conta; definição de "acesso incomum ao cofre"; `so_avisar` depois do Ciente (calado ou lembrete a cada disparo). A faixa de cota foi unificada na régua do usuário (06/12/2026).
- Tela (pendente, outro agente; o servidor já entrega): tirar o cartão "faixa de cota 60/85" da configuração de Notificações; acrescentar `disk` na tela de faixas (`/cockpit/config/`); seletor de `severidade` na regra `so_avisar`; os tipos novos do catálogo (`rotina.aviso`, `disco.enchendo`, `git.main_a_frente_de_prod`, `deploy.sem_backup`); colunas `env`, `commit_sha` e `job_id` dos deploys em `/api/infra`.
- Para a publicação gravar de verdade (exige o "sim"): script de deploy que imprima `z-cockpit-deploy-commit: <sha>`, alvo `deploy` na forma objeto em `/etc/z-cockpit/job-targets.json` e `deploy` nos `--kinds` do runner.

## Estado em produção (06/12/2026)

- Fases 1 a 3 e as lacunas da fase 2 no ar (commits até `b238098`); front publicado (`6f1e002`).
- Senha do cockpit reativada (`mcmds cockpit-senha`); a cópia de segurança do `cockpit.env` agora inclui `COCKPIT_ZVAULT_TOKEN_FILE`.
- Timers `z-cockpit-tick` (1 min) e `z-cockpit-notify` (30 s do minuto) instalados e habilitados. Canais externos continuam desligados.
- Rotinas de exemplo `exemplo-info`, `exemplo-aviso`, `exemplo-critico` criadas pelo `seed-examples` (disparo diário às 01:16, `so_avisar`); apagar com `remove-examples`.
- **Não instalado:** `z-cockpit-ninerouter-export` (exporta o uso do OpenRouter por conta; roda como root; exige o "sim" do Hil), `z-cockpit-task-cron` (substituído pelo tick; não deve ser instalado).
- Crontab de reset de cotas continua sendo quem roda; migração é a fase 5. As units `agent-quota-reset-daily/weekly` estão quebradas (`[[Service]`) e só atrapalham; resolver na fase 5.
- Primeiro tick abriu 4 alertas reais de serviço fora do ar (`zlab-box`, `ollama`, `ollama-api`, `omniroute`).

## Incidente: banco corrompido em `net_traffic` (06/12/2026)

- **Achado:** `pragma integrity_check` acusou `net_traffic` (tabela `WITHOUT ROWID` de amostras de tráfego) e o índice `idx_net_traffic_ts` danificados ("database disk image is malformed"). Já estava assim na cópia das 19:54; as cópias de 05/12 e de 01:11 de 06/12 estavam `ok`. Só essa tabela; as demais passam na checagem por tabela.
- **Causa provável (não confirmada):** desligamento sujo. O servidor reiniciou às 16:34 de 06/12 e o `nginx.conf` foi trocado por uma versão antiga às 15:01 do mesmo dia.
- **Reparo (20:42):** serviços parados, cópia nova (`/var/tmp/cockpit-antes-reparo-2042.db`), 2139 linhas legíveis exportadas (de 04/12 21:53 a 06/12 18:27), tabela e índice recriados, `integrity_check` = `ok`. Perdeu-se só o trecho de tráfego posterior à primeira página danificada.
- **Vigiar:** se o dano voltar sem reinício sujo, investigar disco (`dmesg`, SMART) e o coletor de tráfego.
