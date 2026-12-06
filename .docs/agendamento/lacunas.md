---
id: cockpit.agendamento.lacunas
title: "Lacunas fechadas (06/12/2026) e decisões em aberto"
summary: "O que fechou em 06/12/2026 (so_avisar, exemplos, régua única de cota, disco, deploys), o que falta fora do código e as decisões ainda abertas do Hil."
kind: decision
tags: [agendamento, alertas, decisao, pendencias]
parent: cockpit.agendamento
status: stable
updated: 2026-12-06
---

# Lacunas fechadas (06/12/2026) e decisões em aberto

## Contexto

Fechamento das lacunas das fases 1 e 2, com testes escritos antes do código, mais as pendências que dependem do Hil (deploy e instalação de timers) e as decisões ainda em aberto. Antes disto, leia [fase2.md](fase2.md).

## Código e testes

Código: `server/gate.py` (`so_avisar` com severidade), `server/alert_detectors.py` (4 detectores novos, cota pela
régua), `server/thresholds.py` (sinal `disk`), `server/runner.py` e `server/jobs_core.py` (gravação de `deploys`),
`server/collectors/git.py` (commit da main), `server/routines_cli.py` (exemplos). Testes:
`tests/blue|red/test_alerts_gaps_*`, `tests/blue|red/test_routines_examples_*`, `tests/red/test_db_guard_attack.py`
(todos escritos antes do código).

## Itens fechados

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
   Paulo): o primeiro disparo vem em minutos ou, se o relógio ainda não estiver ligado, logo no primeiro tick (decisão
   7 da fase 1: dispara uma vez e salta), e depois a cada 24 h. Ação `resumo_diario` (script fixo, sem agente,
   idempotente), que a regra impede de rodar: se o Hil tirar a regra, o pior caso é um resumo diário a mais (nunca
   job de agente, por isso não `despachar_tarefas`). Nascem desligados, recebem a regra e só então ligam.
   Idempotente; nome ocupado por rotina alheia nunca é tocado; exemplo que o Hil desligou não é religado.
   `remove-examples` apaga (soft delete) só os `created_by = seed:exemplos`. **Não foi rodado em produção.**
3. **Régua única de cota:** o detector `cota` lê `thresholds.quota` (`warn_pct`, `danger_pct`, `enabled`; mesmas
   bordas do painel: amarelo = aviso, vermelho = critico). `quota_faixa` saiu de `alert_settings` (gravar dá 422;
   linha antiga ignorada). Janelas por provedor (`quota_alert_windows`) e a exceção OpenRouter por conta
   (`quota_contas`) continuam. Efeito em produção: os alertas de cota passam a usar o override atual do Hil (50/85).
4. **Disco:** sinal `disk` na régua do usuário (`warn_pct` 80, `danger_pct` 90, `enabled`; 0 a 100). A coleta já
   existia: o coletor `infra` grava `disks_json` com o uso de `system` (/), `docker` (/var/lib/docker) e `data`
   (/data) do retrato do zlab-dashboard; nenhum coletor novo. Detector `disco.enchendo` (aviso no amarelo, critico no
   vermelho), um por disco, até 32; coletor `infra` fora de `ok` ou disco `null` = mantém.
5. **Deploys com ambiente e commit:** o runner grava `deploys` (projeto, `env`, `commit_sha`, `ok`, `ts`, `job_id`,
   `source = job`) ao concluir um job `deploy` (done, failed ou abandonado). Projeto e ambiente vêm do **alvo** da
   allowlist na forma objeto `{"script": "/caminho", "project": "<slug>", "env": "homol|prod"}` (a forma antiga, só o
   script, continua valendo para executar, mas não grava e deixa um evento). O commit vem da linha
   `z-cockpit-deploy-commit: <sha>` impressa pelo script (a última vale; formato estrito). O coletor git passou a
   gravar `git_state.main_commit` (ref local `refs/heads/main`, sem fetch). Detectores: **main à frente de prod**
   (`git.main_a_frente_de_prod`, info, só no resumo diário; "diferente" conta como "à frente", porque sem git no tick
   não dá para saber se é ancestral) e **deploy sem backup recente** (`deploy.sem_backup`, aviso; só deploys em
   **prod**; o backup considerado é o último com `ts` até a hora do deploy, serviço de mesmo nome do projeto, contra
   o aviso de `thresholds.backup`; projeto sem nenhum backup cadastrado não alerta; resolve quando o sinal de backup
   atual volta a verde ou a régua de backup é desligada). Com isso a publicação homol/prod (concluída/falhou) passa a ter produtor.
6. **Pendente (não implementado de propósito):** acesso incomum ao cofre (sem definição de "incomum" nem fonte de
   auditoria). O coletor OpenRouter por conta foi implementado em 06/12/2026 (item 13 de "Lacunas fechadas"; falta
   instalar a unidade, com o "sim" do Hil).
7. **Guarda do banco de produção nos testes** (incidente de 05/12/2026): ver [seguranca.md](../seguranca.md).

## O que falta fora do código

**O que falta fora do código (exige o Hil):** não existe script de deploy nem alvo `deploy` em
`/etc/z-cockpit/job-targets.json`; o timer do runner instalado pega só `backup,restart_service`. Para a publicação
gravar de fato: escrever o script (que imprima `z-cockpit-deploy-commit: <sha>`), cadastrar o alvo na forma objeto e
incluir `deploy` no runner, cada passo com o "sim".

## Decisões em aberto (do Hil)

- ~~Unificar a faixa de cota dos alertas com a do RAG?~~ Unificada em 06/12/2026 (régua do usuário).
- ~~Nomes das contas do OpenRouter e o coletor~~ Feito em 06/12/2026 (coletor `ninerouter`); só falta instalar o exportador.
- Acesso incomum ao cofre: o que é "incomum" e de onde vem a auditoria do broker.
- `so_avisar` depois do Ciente: fica calado (atual) ou cada disparo reabre (lembrete)?

- Trazer as mudanças do remoto para a cópia local (`fetch` seguro): não pedido; fica fora até o Hil querer.
