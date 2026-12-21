---
id: cockpit.api.rotinas
title: "API: rotinas, portão de regras e eventos"
summary: "Rotinas (CRUD, pausa, retomada), regras do portão, configurações das rotinas e eventos `pipeline_events`. Leia ao criar ou alterar rotina pela API."
kind: reference
tags: [api, rotinas, agendamento, eventos, portao]
parent: cockpit.api
status: stable
updated: 2026-12-21
---

# API: rotinas, portão de regras e eventos

> **TL;DR:** Rotas: `/api/routines` (POST, PATCH, pause, resume, run-now, DELETE, settings), `PUT /api/gate-rules`, `DELETE /api/gate-rules/{id}`, eventos só leitura.

## Contexto

Plano 09, fase 1: rotina nunca executa, apenas cria jobs; só o `hil` com sessão local escreve. Desenho em [agendamento.md](../agendamento.md). Faz parte da referência da API: índice em [api.md](../api.md).

## Rotinas, regras de execução e eventos (plano 09, fase 1)

Desenho em [agendamento.md](../agendamento.md). Rotina = tudo que roda sem o Hil clicar. Ela **nunca executa**: o
relógio (`python -m server.routines --tick`, timer `z-cockpit-tick` de 1 min) avalia o portão e cria jobs pelo
caminho de sempre (permissão do agente, aprovação, runner). Nenhuma rota executa nada.

## Leitura

Segue `COCKPIT_AUTH_READS`, como as outras leituras. Agentes leem as rotinas e os eventos.

| Rota | Devolve |
| --- | --- |
| `GET /api/routines?owner=` | `{"routines": [...]}`: `id`, `name`, `description`, `owner`, `trigger {kind, expr, timezone}`, `action {kind, params, implemented}`, `enabled`, `paused_at`, `paused_by`, `paused_reason`, `fail_streak`, `next_due_at`, `last_due_at`, `max_retries`, `retry_delays_min`, `heartbeat_timeout_min`, `rules` (regras próprias), `last_run_at` e `last_state` (último disparo), `used_today` (disparos que contaram no limite do dia, no fuso da rotina) |
| `GET /api/routines/{id}` | uma rotina (apagada: 404). A lista e o detalhe incluem `scripts` (nomes, caminhos, lacunas) e `script_gaps` do alvo |
| `GET /api/routines/{id}/runs?limit=50` · `GET /api/routines/runs?routine_id=&state=&limit=` | disparos: `scheduled_for`, `attempt`, `state` (`processando`, `pendente`, `aguardando`, `concluido`, `falhou`, `pulado`, `so_aviso`, `cancelado`), `decision` (`passou`, `fila`, `pulou`, `so_avisar`), `reason`, `failure_kind`, `job_id`, `not_before`, `result` |
| `GET /api/routines/catalog` | vocabulário fechado: ações (com `implemented`, `idempotent` e o schema dos parâmetros), gatilhos, tipos de regra, tipos de evento |
| `GET /api/routines/settings` | padrões globais: `max_agent_jobs` (5), `max_script_jobs` (2), `heartbeat_timeout_min` (30), `max_retries` (3), `retry_delays_min` ([1, 5, 30]), `max_fires_per_tick` (10) |
| `GET /api/gate-rules?routine_id=&scope=global` | regras: `id`, `routine_id` (null = global), `kind`, `params`, `enabled`, `description` |
| `GET /api/pipeline-events?routine_id=&kind=&agent=&job_id=&severity=&since_id=&before_id=&limit=100` (também `GET /api/routines/pipeline-events`) | eventos, o mais novo primeiro: `ts`, `kind`, `severity` (`info`, `aviso`, `critico`), `message` (português), `routine_id`, `run_id`, `job_id`, `agent`, `detail` (redigido). Paginação: `next_before_id` (id do último da página, ou `null` se a página veio incompleta) vai em `before_id` |
| `GET /api/routines/status` | relógio e concorrência: `last_tick_at` (último tick bem-sucedido, `engine_state.tick_last_at`; `null` = nunca rodou), `tick_age_s`, `stalled` (idade acima de `stall_after_min`, padrão 5), `running_agent_jobs`, `running_script_jobs`, `limits {max_agent_jobs, max_script_jobs}` |

## Escrita

Só o humano `hil` com sessão `local` própria (mesma regra de `run-grant`). **401** sem sessão; **403**
token de agente, outro usuário, modo `stub`, sessão emprestada ou `Origin` de outro host. Corpo estrito (campo
extra, tipo errado ou faltando: **422** com `detail = [{"field", "message"}]` em português), até 16 KB (**413**).

### `POST /api/routines` (201)

```json
{ "name": "despachar-tarefas", "description": "pega tarefas prontas", "owner": "servidor",
  "trigger": {"kind": "cron", "expr": "*/10 * * * *", "timezone": "America/Sao_Paulo"},
  "action": {"kind": "despachar_tarefas", "params": {"max_jobs": 5}},
  "enabled": true, "max_retries": null, "retry_delays_min": null, "heartbeat_timeout_min": null }
```

- `name`: `[a-z0-9][a-z0-9_-]{1,59}`, único entre as rotinas não apagadas (**409** se repetido). `owner`: `servidor`
  ou agente da lista de execução.
- `trigger.kind`: `cron` (5 campos, só dígitos e `* , - /`, até 100 caracteres, sem nomes nem `@daily`; expressão
  que nunca dispara é recusada) ou `intervalo` (minutos, 1 a 10080, só dígitos). `evento` é modelado e ainda
  recusado. `timezone`: nome IANA (padrão `America/Sao_Paulo`); o cron e o limite do dia usam esse fuso.
- `action.kind`: vocabulário fechado. Implementadas: `despachar_tarefas` (`params: {"max_jobs": 1..50}`,
  padrão 5) e `resumo_diario` (`params: {}`; script fixo, sem agente: ver Alertas). `rodar_agente`, `script_zcron` e `coletor` são modeladas (parâmetros validados) e recusadas com
  "ainda não implementada". Nunca há comando em texto livre.
- `max_retries` (0 a 3), `retry_delays_min` (1 a 3 esperas de 1 a 1440 min), `heartbeat_timeout_min` (1 a 1440):
  `null` = padrão global.

### `PATCH /api/routines/{id}`

Campos aceitos: `description`, `trigger`, `action_params` (da mesma ação), `enabled`, `max_retries`,
`retry_delays_min`, `heartbeat_timeout_min`. `name`, `owner`, o tipo da ação e os campos de estado (`paused_at`,
`fail_streak`, `next_due_at`) não são editáveis (**422**). Trocar o gatilho recalcula o próximo disparo.

### `POST /api/routines/{id}/pause` · `POST /api/routines/{id}/resume` · `DELETE /api/routines/{id}`

Pausar não cancela jobs já criados. Retomar (inclusive a rotina pausada pelo portão por falhas seguidas) zera
`fail_streak`, cancela tentativas pendentes e recalcula o próximo disparo; só o hil retoma. Apagar é soft delete:
o nome fica livre, as regras da rotina saem, os disparos e os eventos ficam.

### `POST /api/routines/{id}/run-now`

Recebe corpo vazio e devolve **202** com o disparo solicitado. O relógio pega o disparo na próxima volta com vaga, aplica o mesmo portão e encaminha qualquer job pelo fluxo de aprovação e runner. O pedido preserva `next_due_at` e `last_due_at`. Uma solicitação em fila ou processamento é reaproveitada. Rotina desligada ou pausada retorna **409**. O evento `routine.manual_requested` registra o autor.

Ativar e desativar usam `PATCH` com `enabled`. Uma pausa existente continua em vigor até a retomada.

### `PUT /api/gate-rules` · `DELETE /api/gate-rules/{id}`

```json
{ "routine_id": 12, "kind": "limite_dia", "params": {"max": 3}, "enabled": true }
```

`routine_id` obrigatório e explícito (`null` = regra global). Uma regra por tipo e escopo: o `PUT` cria ou
substitui. A regra da rotina vence a global do mesmo tipo; regra desligada é ignorada. Tipos e parâmetros:

| Tipo | Parâmetros (todos obrigatórios; `null` onde indicado) | Efeito |
| --- | --- | --- |
| `janela` | `inicio`, `fim` (`HH:MM`), `dias` (lista de `dom seg ter qua qui sex sab` ou `null` = todos), `fuso` (IANA) | fora: `pulou`. `fim < inicio` atravessa a meia-noite (a parte da madrugada pertence ao dia de início) |
| `uma_por_vez` | nenhum | `pulou` se a rotina tem disparo aberto ou job `requested/approved/running` criado por ela |
| `limite_dia` | `max` (inteiro 1..10000 ou `null` = sem limite) | `pulou` ao atingir; conta disparos e tentativas que passaram no dia do fuso da rotina |
| `aprovacao` | `modo`: `automatica_por_permissao` (padrão) ou `sempre_humana` | `sempre_humana`: decisão `fila`, o job nasce `requested` |
| `recursos` | `carga_max` (por CPU), `memoria_livre_min_mb`, `disco_livre_min_pct` (cada um ou `null`; ao menos um) | `pulou` com o valor lido; leitura falhou = `pulou` |
| `pausa_por_falha` | `falhas` (1..100 ou `null` = nunca) | N falhas finais seguidas pausam a rotina; sem regra = 3 |
| `sensivel` | `modo`: `bloquear` ou `pedir_aprovacao` | vale para a rotina (nome/descrição) e, no despacho, para cada tarefa |
| `so_avisar` | `severidade` opcional: `info`, `aviso` (padrão) ou `critico` (`{}` antigo vale `aviso`) | nunca cria job: grava `gate.skipped` e `routine.notice` (com a severidade) e abre o alerta `rotina.aviso` |

### `PUT /api/routines/settings`

Corpo com as seis chaves de `GET /api/routines/settings`, todas obrigatórias. `max_agent_jobs` 1..8 (quantos agentes rodam juntos; só o mesmo agente ou o mesmo projeto esperam, ver [execução](../seguranca/execucao.md)),
`max_script_jobs` 1..16, `heartbeat_timeout_min` 1..1440, `max_retries` 0..3, `retry_delays_min` com uma espera
por nova tentativa, `max_fires_per_tick` 1..100.

### Eventos (`pipeline_events`)

Só leitura pela API; não há rota de escrita, edição ou remoção. Tipos: `routine.created|updated|paused|resumed|
deleted|due|notice`, `rule.set|deleted`, `settings.updated`, `gate.passed|queued|skipped`, `job.created`,
`run.started|succeeded|failed|timeout|retry_scheduled|cancelled`, `dispatch.agent_paused`, `tick.slow` e, da fase 2,
`alert.raised|resolved|reminded|acknowledged|dismissed`, `channel.set|test`, `notify_rule.set|deleted`,
`alert_settings.updated`, `delivery.failed` (o motor de alertas grava estes e nunca os consome) e `seed.examples`
(comando de operador `python -m server.routines_cli`, ver [agendamento.md](../agendamento.md)). `run.failed` traz
`detail.nova_tentativa` (true = ainda vai repetir; o alerta só abre na falha final). Retenção: 90 dias.

## Rotinas no lugar do cron (13/12/2026)

- Ações: `script_zcron` cria job `script` com alvo da lista `script` de `/etc/z-cockpit/job-targets.json`; quem roda é `z-cockpit-script-runner` (usuário `melchior`). `rodar_agente` entrega uma tarefa simples ou recorrente a um agente, pelas permissões dele; a recorrente volta a `aberta`.
- Gatilho `evento`: `tarefa_aprovada`, `execucao_terminou` ou `alerta_aberto`.
- `POST /api/routines/propose`: agente propõe; a rotina nasce desligada e só o hil liga (até 5 esperando por autor).
- Resets de cota: rotinas ligadas às tarefas servidor#S-03, S-04 e S-05 (antes eram 3 linhas de crontab).

