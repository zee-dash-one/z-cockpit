---
id: cockpit.agendamento.nucleo
title: "Rotinas: como o relógio e o portão se comportam"
summary: "Tick, portão de regras, tentativas, concorrência, despacho e o aviso so_avisar: o comportamento em vigor. Leia antes de alterar routines.py ou gate.py."
kind: reference
tags: [agendamento, rotinas, portao]
parent: cockpit.agendamento
status: stable
updated: 2026-12-07
---

# Rotinas: como o relógio e o portão se comportam

## Contexto

Comportamento em vigor do relógio e do portão (o Hil pode mudar qualquer regra). O desenho está em [desenho.md](desenho.md) e [regras-alertas.md](regras-alertas.md). O relógio (`z-cockpit-tick`) está ligado; hoje só existem as três rotinas de exemplo.

## Código e testes

Código: `server/routines.py` (tick, disparos, tentativas, eventos, padrões), `server/gate.py` (portão),
`server/cronexpr.py` (cron de 5 campos), `server/routine_dispatch.py` (ação `despachar_tarefas`),
`server/api_routines.py` (rotas). Testes: `tests/blue|red/test_routines_*`, `test_despachar_tarefas_*`.
Contrato em [api.md](../api.md), garantias em [seguranca.md](../seguranca.md), tabelas em [modelo-dados.md](../modelo-dados.md).

## Regras em vigor

Valem hoje:

1. **"Até 3 tentativas" = até 3 novas execuções depois da falha** (glossário: tentativa = nova execução depois de
   uma falha), com esperas 1, 5 e 30 min: no máximo 4 execuções por disparo. Padrão global `max_retries` e
   `retry_delays_min`; por rotina, `max_retries` de 0 a 3 (0 = nunca repete).
2. **Idempotência é do tipo de ação** (catálogo do servidor), não um campo que o Hil marca: `despachar_tarefas` e
   `coletor` sim; `rodar_agente` e `script_zcron` não. Job `deploy` ou `restart_service` nunca repete, qualquer
   que seja a ação ou a configuração.
3. **Classificação da falha:** exceção de banco ocupado, timeout ou conexão = transitória; texto com quota/cota/
   "usage limit" = cota esgotada; saída 124, "timeout", "rate limit", 429 = transitória; o resto = permanente
   (falha fechada: na dúvida, não repete).
4. **Timeout sem batimento:** o batimento hoje é do **runner** (thread que grava `jobs.heartbeat_at` a cada
   minuto enquanto o processo roda), não do agente. Serve para pegar runner morto ou travado. O tick marca o
   disparo `falhou`/`timeout` e grava `run.timeout`, mas **não mata o processo** (não há canal para isso) e não
   repete (o processo pode estar vivo). O teto de duração total por tipo de job do runner continua (agente 900 s,
   backup 3600 s): o padrão de 30 min sem batimento só pesa para jobs mais longos que isso. Batimento vindo do
   próprio agente (contrato do wrapper) fica para depois.
5. **Concorrência global** no `claim` do runner (dentro da transação): padrão 1 `run_agent` e 2 scripts `running`,
   e nunca dois jobs do mesmo agente (vale mesmo se o Hil subir o limite de agentes).
   Os timers `runner` e `agent-runner` são os executores; uni-los ao relógio está pendente e exige o "sim".
6. **Espalhar disparos (desvio do desenho):** "espalhar em alguns segundos" não cabe num relógio de 1 minuto sem
   o tick dormir. Um deslocamento fixo de segundos por rotina foi testado e descartado: com o timer no segundo 0,
   só atrasava quase todas as rotinas em 1 minuto. O que espalha de fato: o teto de disparos por volta
   (`max_fires_per_tick`, padrão 10; o resto fica para o minuto seguinte, sem descarte) e a concorrência global do
   runner (os jobs criados juntos executam um de cada vez). A rotina dispara no horário exato do gatilho.
7. **Depois de parado**, a rotina dispara uma vez e salta para o próximo horário (sem repor os perdidos); o evento
   `routine.due` diz que houve atraso.
8. **Fuso:** cada rotina tem o seu (padrão `America/Sao_Paulo`); o cron e o limite do dia usam esse fuso. A regra
   `janela` tem o próprio `fuso`.
9. **Regra da rotina substitui a global** do mesmo tipo; regra desligada não conta (a global volta a valer).
   Sem regra `aprovacao` = `automatica_por_permissao`; sem regra `pausa_por_falha` = pausa após 3 falhas finais.
10. **`sensivel`** vale para a rotina (nome e descrição) e, no despacho, para cada tarefa: `bloquear` pula mesmo
    com `allow_sensitive` na permissão; `pedir_aprovacao` cria `requested`. Sem a regra, vale a permissão do agente
    (como antes). A lista de palavras é a de `run_grants`.
11. **Agente sem permissão vigente nunca recebe job da rotina**, nem com `sempre_humana`/`pedir_aprovacao`.
12. **`uma_por_vez`** olha disparos abertos e jobs criados pela rotina (`jobs.routine_run_id`).
13. **Apagar rotina é soft delete:** disparos e eventos ficam; o nome fica livre.
14. **`pipeline_events`:** sem FK, `UPDATE` sempre recusado e `DELETE` recusado antes de 90 dias (a retenção
    poderá apagar); detalhe redigido por chave e por valor, até 4000 caracteres.
15. **Gatilho `evento`** e as ações `rodar_agente`, `script_zcron`, `coletor`: modelados (CHECK do banco e schema
    de parâmetros no catálogo), recusados pela API; se aparecerem no banco, o portão pula.
16. **`requested_by` do despacho:** `rotina:<nome>` (era `cron`); `task_events.actor` igual, `source = "rotina"`.
    A pausa por 3 falhas do agente virou o evento `dispatch.agent_paused` (antes ia para `events`).
17. **Banco ocupado no meio do tick:** o disparo que o portão ainda não decidiu volta para a fila (`pendente`), sem
    contar como falha; o que já passou do portão e ficou largado é fechado como falho, sem repetir.
18. **Resultado do despacho** em `routine_runs.result_json` é compacto: jobs criados e pulados contados por motivo.
19. **Tabelas antigas:** `migrate()` apaga `alerts` (formato antigo, com `schedule_id`) e `schedules` só se
    estiverem vazias (produção: 0 linhas). As rotas planejadas `GET /api/schedules` saíram do plano.

## Aviso sem executar (so_avisar) e exemplos

1. **`so_avisar` gera alerta visível (`rotina.aviso`).** A regra aceita `severidade` (`info|aviso|critico`, padrão
   `aviso`; a regra antiga `{}` vale `aviso`). O evento `routine.notice` leva a severidade. O detector é de
   **estado**: vivo = rotina ativa (não apagada, ligada, não pausada) com `so_avisar` efetiva e cujo **último
   disparo decidido pelo portão** foi `so_avisar`; severidade = a da regra; fingerprint `rotina.aviso:<id>`; resumo
   = `<nome>: <descrição>` (redigida, uma linha). **Resolve** quando a rotina é pausada, desligada ou apagada, a
   regra sai ou é desligada, ou o último disparo decidido não foi `so_avisar` (ex.: pulou pela janela); voltar a só
   avisar abre linha nova. Mudar a severidade da regra é transição (resolve e abre outro). Reaviso, canais e dedupe
   são os do motor: `info` fica só no histórico e no resumo diário, `aviso` no sininho (reaviso 24 h), `critico` no
   sininho + Telegram (reaviso 4 h). Por que estado e não evento: um cursor novo nasceria no fim da espinha e o
   primeiro aviso depois da atualização se perderia; e evento forjado na espinha não abre alerta.
   **Ciente (decisão, o Hil pode mudar):** como nos demais alertas, o "Ciente" para o reaviso e o alerta fica
   `reconhecido` enquanto a rotina continuar só avisando; disparos seguintes **não** reabrem nem renotificam. Se o
   Hil quiser "lembrete diário" (cada disparo depois do Ciente reabre), é uma mudança pequena no motor.
2. **Exemplos:** `python -m server.routines_cli seed-examples` cria `exemplo-info`, `exemplo-aviso` e
   `exemplo-critico` (`so_avisar` com a severidade do nome; descrição começando por "Exemplo:"), `created_by =
   seed:exemplos`, evento `seed.examples`. **Desvio:** o nome não pode começar por "Exemplo:" porque a regra de nome
   das rotinas (`[a-z0-9][a-z0-9_-]{1,59}`) não aceita maiúscula, espaço nem `:`, e afrouxá-la mudaria a API; o
   "Exemplo:" está na descrição, que aparece no alerta. Gatilho: cron diário no horário de agora + 5 min (fuso de São
   Paulo): o primeiro disparo vem em minutos ou, se o relógio ainda não estiver ligado, logo no primeiro tick (depois de parado, dispara uma vez e salta), e depois a cada 24 h. Ação `resumo_diario` (script fixo, sem agente,
   idempotente), que a regra impede de rodar: se o Hil tirar a regra, o pior caso é um resumo diário a mais (nunca
   job de agente, por isso não `despachar_tarefas`). Nascem desligados, recebem a regra e só então ligam.
   Idempotente; nome ocupado por rotina alheia nunca é tocado; exemplo que o Hil desligou não é religado.
   `remove-examples` apaga (soft delete) só os `created_by = seed:exemplos`. Os três exemplos estão criados e ligados em produção.
