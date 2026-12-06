# 40 — Permissão por agente e cron que pega tarefas (plano)

**Status:** fases 1, 2 e 3 feitas (fase 3 reescrita em 05/12/2026 como a ação de rotina `despachar_tarefas`, `server/routine_dispatch.py`; o `task_cron` e as unidades `z-cockpit-task-cron.*` saíram, ver plano 09) (05/12/2026; tabela `agent_run_grants`, porque `agent_grants` já é a concessão de escrita de tarefas; rotas `GET|PUT|DELETE /api/agents/{agent}/run-grant`; campo extra `allow_sensitive`). Fases 4–5 pendentes. **Pedido do Hil (05/12/2026):** o fluxo é "com agente decidimos as tarefas e registramos no cockpit; depois, por pedido ou por cron, os agentes pegam as tarefas e começam a resolver". A aprovação **depende da autorização do agente**: com permissão vigente, o aceite já está dado; sem ela, o job espera na fila. Modelo: **opus** para o desenho e a segurança, **sonnet/haiku** para o resto. Cada fase termina com testes (blue e red) e commit.

## Decisões do Hil

1. A autorização fica **no agente**, não em cada job.
2. **Todo limite é opcional.** Limite por dia pode ser "sem limite"; tier, repositório e validade também podem ser "livre". Liberdade total é possível **se o Hil conceder**. O padrão de um agente novo é **não rodar sozinho**.
3. O cron **pega** tarefas; o pedido manual (caixa "Também pedir execução agora") continua existindo.

## Modelo

Permissão por agente (campos, todos editáveis só pelo `hil` com sessão local):

| Campo | Valores |
|-------|---------|
| `auto_run` | `false` (padrão) ou `true` |
| `tiers` | lista (`light`, `heavy`) ou `null` = qualquer |
| `repos` | lista de repositórios ou `null` = qualquer sob `COCKPIT_REPOS_BASE` |
| `daily_limit` | inteiro ou `null` = sem limite |
| `expires_at` | data ou `null` = até revogar |
| `revoked_at` | preenchido ao revogar (efeito imediato) |

Cron: para cada tarefa pronta (aberta, com `assigned_to`, dependências feitas), confere a permissão do agente. Dentro → cria o job já aprovado, com `approved_by = "permissão:<agente>"`. Fora → cria `requested` e espera o Hil.

## O que não muda (mesmo com liberdade total)

- Prompt e `cwd` continuam montados pelo servidor; `cwd` revalidado no runner.
- Tudo auditado (quem aprovou: humano ou permissão; qual permissão).
- Botão de revogar com efeito imediato; cron relê a permissão a cada execução.
- Reveal de segredo continua recusado a agente; o cofre não é aberto por job.

## Pontos a decidir antes de construir (propostas do orquestrador)

- Tarefas de segurança, deploy e cofre ficam fora da aprovação antecipada **por padrão**; o Hil pode liberar por permissão (opção explícita, com aviso na tela).
- Falhas seguidas (ex.: 3 jobs seguidos com erro) pausam a permissão sozinhas até o Hil reativar. É opcional e desligável.

## Fases

1. **Desenho e testes red** (opus): esquema da permissão, regras de avaliação, ataques (escalada de tier, repositório fora da lista, permissão expirada/revogada, corrida no limite diário).
2. **Servidor**: tabela `agent_grants`, rotas de leitura/edição (só `hil`), avaliação na criação do job, evento de auditoria.
3. **Cron**: coletor/timer que seleciona tarefas prontas e cria jobs (aprovados por permissão ou `requested`).
4. **Tela**: em Agentes, painel "Permissões" por agente (campos acima, revogar, histórico) com guia curto.
5. **Regra no `AGENTS.md`** só quando 2–3 estiverem em produção:
   > Todo job criado pela UI ou pelo cron passa por aprovação: humana (`hil`), ou antecipada por uma permissão vigente do agente (definida por `hil`, revogável). Sem permissão vigente, o job espera na fila.

Hoje o `AGENTS.md` diz "Todo job criado pela UI passa por aprovação humana (`hil`)" (commit `c6f858b`) e continua verdadeiro até a fase 2.

## Atualização (05/12/2026)

Feito: o cron da fase 3 foi **reescrito como a rotina `despachar_tarefas`** do sistema central de rotinas (ver [09](09-agendamento-alertas.md) e [.docs/agendamento.md](../.docs/agendamento.md)). O timer `z-cockpit-task-cron` saiu do repo; o relógio é o `z-cockpit-tick`. A permissão por agente e a avaliação do despacho permanecem e viram a regra `aprovacao` do portão.
