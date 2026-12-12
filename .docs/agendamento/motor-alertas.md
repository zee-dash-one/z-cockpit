---
id: cockpit.agendamento.motor-alertas
title: "Alertas: motor, detectores e entregas"
summary: "Onde roda cada passo, detectores, reaviso, silêncio, cota, disco, deploys e o coletor OpenRouter por conta: o comportamento em vigor. Leia ao mexer em alerts.py ou notify.py."
kind: reference
tags: [agendamento, alertas, canais]
parent: cockpit.agendamento
status: stable
updated: 2026-12-12
---

# Alertas: motor, detectores e entregas

## Contexto

Comportamento em vigor dos alertas, canais e entregas, incluindo Telegram e e-mail (canais nascem desligados). O passo de entrega (`z-cockpit-notify`) está ligado.

## Código, execução e detectores

Código: `server/alerts.py` (motor, catálogo, configuração, canais, regras, resumo), `server/alert_detectors.py`
(registro de detectores), `server/notify.py` (passo de entrega), `server/api_alerts.py` (rotas). Testes:
`tests/blue/test_alerts_blue.py`, `tests/red/test_alerts_attack.py`. Contrato em [api.md](../api.md), garantias em
[seguranca.md](../seguranca.md), tabelas em [modelo-dados.md](../modelo-dados.md).

**Onde roda o quê:** o tick (sem rede, sem cofre) grava o batimento (`engine_state.tick_last_at`), roda os
detectores, aplica as transições, grava as entregas `pendente` e os reavisos. O passo `python -m server.notify
--deliver` (timer próprio, segundo 30) checa o relógio, envia com timeout e grava o resultado. A rota "testar canal"
só enfileira.

**Detectores implementados** (`GET /api/alerts/catalog`): rotina falhou (só falha final, `run.failed` com
`nova_tentativa: false`; resolve no `run.succeeded`), rotina pausada pelo portão, relógio parado, job esperando
aprovação, publicação homol/prod (`deploys` com `env` e `project_changes` de homol/prod), tarefa em danger (três
casos), cofre broker fora (motivo `broker_fora` gravado pelo coletor `vault`), cofre trancado com rotina que precisa
dele (flag `uses_vault` da ação; nenhuma ação usa hoje, então nunca dispara), backup atrasado e certificado
(`derive.py` e faixas do usuário), serviço e contêiner fora (último `infra_samples` e detalhe do coletor `docker`; contêiner parado com saída 0, como o `zlab-box` sob demanda, vai para `stopped` e não alerta, só saída diferente de 0 ou reinício contam como `down`),
cota de agente e login falhando em série (`login_attempts`).

**Não implementado** (motivo também no catálogo): acesso incomum ao cofre (sem definição de "incomum" nem fonte).

## Regras em vigor

Valem hoje (o Hil pode mudar qualquer uma):

1. **Um alerta por transição; troca de severidade é transição:** o mesmo fingerprint de `aviso` para `critico`
   resolve o de aviso ("mudou para critico") e abre um novo. Ocorrência repetida de evento soma `count`; o estado
   observado de novo só atualiza `last_at`.
2. **Evento único** (publicação concluída, resumo diário, teste de canal) nasce `resolvido` e mesmo assim é
   entregue; não conta como aberto.
3. **Reaviso** rearma a mesma entrega (`round` + 1) quando passa o prazo da severidade ou do tipo; o sininho só
   marca a rodada. Não há escalada: canal cadastrado depois não entra num alerta já aberto.
4. **Dispensar** um alerta vivo o cala (entregas pendentes puladas) e o mantém vivo para não reabrir a cada minuto;
   ele resolve quando a condição acaba. Apagado 90 dias depois de dispensado.
5. **Silêncio noturno adia** (a entrega fica `pendente` com `next_attempt_at` no fim do silêncio, sem gastar
   tentativa) em vez de descartar; se o alerta for reconhecido ou resolvido antes, a entrega é pulada. Silêncio
   temporário por tipo ou rotina **pula** as entregas externas (o sininho continua), até 24 h.
6. **Resolvido antes do envio:** entrega pendente de alerta resolvido é pulada (exceto evento único).
7. **Relógio parado:** o tick grava o último tick bem-sucedido; quem checa é o passo de entrega (outro processo e
   timer) e também o próprio tick (que só pode resolver). Tick que nunca rodou não alerta (timer não instalado).
8. **Cota:** vale só a régua do usuário (`thresholds.quota`); janelas por provedor em `quota_alert_windows`.
9. **OpenRouter por conta (cadastro mínimo):** `quota_contas = {"openrouter": {"unidade": "requests",
   "contas": [{"nome": "a", "limite": 1000}, {"nome": "b", "limite": 1000}]}}` e uma linha de `quotas` por conta com
   provider `openrouter-<conta>:requests` (cabe na regex do coletor), janela `daily`. O coletor `ninerouter`
   grava essas linhas (ver o item sobre a fonte, abaixo). **Toda conta ativa alerta**, esteja ou não no cadastro: o
   limite é o de `quota_contas` se houver, senão 1000. O total `openrouter:requests` não alerta.
10. **Login em série:** 10 falhas em 15 min (proposta, configurável), `critico`, resolve só com o Ciente; o resumo
    traz número de falhas e de IPs, nunca o usuário tentado.
11. **Tarefa em danger:** "há N dias" é medido por `tasks.updated_at` (última mudança): 3 dias para alta sem
    responsável, 7 para em andamento parada e para dependência parada (proposta, configurável).
12. **Resumo diário** é a ação `resumo_diario` (script fixo, sem agente): grava um alerta `info` de evento único com
    seções (alertas info/aviso abertos, resolvidos do dia, jobs em 24 h, tarefas, cota, mudanças do dia) e entrega
    nos canais de `resumo_diario.canais`. Um por dia local; o horário (7h) é o cron da rotina, que o Hil cria.
13. **Tick ok** = a volta das rotinas não ficou presa em banco ocupado; só então o batimento é gravado.

## OpenRouter por conta: fonte e coletor

**Implementado; o exportador ainda não está instalado.** O uso real fica no
9router (contêiner `9router`, banco `db/data.sqlite` do volume `9router-data`, só root lê). Decisão: só
OpenRouter e só contas **ativas** (`providerConnections.isActive`); conta ativada depois entra sozinha; outros
provedores ficam fora (lista `PROVIDERS` em `server/collectors/ninerouter.py` e no exportador, fácil de estender).
- **Exportador** `deploy/bin/ninerouter-usage-export.py` (root, 5 min, sem rede; unidade
  `z-cockpit-ninerouter-export.*`): conta linhas de `usageHistory` com `provider='openrouter'` e status `ok` ou
  `success`, por conta e **dia UTC** (mesmo corte do OpenRouter), hoje + 6 dias, e grava
  `/opt/data/z-cockpit/host/ninerouter-openrouter.json` (`{v, generated_at, provider, accounts:[{name, active,
  today, days}]}`; `0640 zcockpit`, atômico). Falha (banco ausente/corrompido, nenhuma conta) não toca o JSON anterior.
- **Coletor** `ninerouter` (5 min; selo stale em 15 min): valida tamanho (64 KB), esquema estrito e idade
  (`generated_at` até 15 min; velho = `unavailable`). Grava em `quotas` `openrouter-<conta em minúsculas>:requests`,
  janela `daily`, `used` = requisições de hoje (dia UTC de agora; se o dia virou desde o arquivo, vale a contagem
  do dia novo, ausente = 0) e `lim` = limite do cadastro `quota_contas` (padrão **1000**). Conta inativa não gera
  linha; se já havia uma, grava-se uma linha "encerrada" (`used`/`lim` nulos) que os detectores e as telas
  ignoram, e o alerta resolve. O nome da conta no cadastro é o nome do 9router em minúsculas (ex.:
  `openrouter_hz`); nome que não cabe na regra do cadastro (24 caracteres) é pulado com aviso.
- **Alerta:** `detect_quota` só mudou para aceitar conta ativa fora do cadastro nos provedores de
  `AUTO_ACCOUNT_PROVIDERS` (`openrouter`); as faixas vêm da régua `thresholds.quota`, que o Hil ajusta (nunca fixas no código). Os demais
  provedores seguem como antes.

## Cota, disco e deploys

1. **Régua única de cota:** o detector `cota` lê `thresholds.quota` (`warn_pct`, `danger_pct`, `enabled`; mesmas
   bordas do painel: amarelo = aviso, vermelho = critico). `quota_faixa` saiu de `alert_settings` (gravar dá 422;
   linha antiga ignorada). Janelas por provedor (`quota_alert_windows`) e a exceção OpenRouter por conta
   (`quota_contas`) continuam. Vale o ajuste que o Hil fizer em Configuração.
2. **Disco:** sinal `disk` na régua do usuário (`warn_pct` 80, `danger_pct` 90, `enabled`; 0 a 100). A coleta já
   existia: o coletor `infra` grava `disks_json` com o uso de `system` (/), `docker` (/var/lib/docker) e `data`
   (/data) do retrato do zlab-dashboard; nenhum coletor novo. Detector `disco.enchendo` (aviso no amarelo, critico no
   vermelho), um por disco, até 32; coletor `infra` fora de `ok` ou disco `null` = mantém.
3. **Deploys com ambiente e commit:** o runner grava `deploys` (projeto, `env`, `commit_sha`, `ok`, `ts`, `job_id`,
   `source = job`) ao concluir um job `deploy` (done, failed ou abandonado). Projeto e ambiente vêm do **alvo** da
   allowlist na forma objeto `{"script": "/caminho", "project": "<slug>", "env": "homol|prod"}` (a forma antiga, só o
   script, continua valendo para executar, mas não grava e deixa um evento). O commit vem da linha
   `z-cockpit-deploy-commit: <sha>` impressa pelo script (a última vale; formato estrito). O coletor git passou a
   gravar `git_state.main_commit` (ref local `refs/heads/main`, sem fetch). Detectores: **main à frente de prod**
   (`git.main_a_frente_de_prod`, info, só no resumo diário; "diferente" conta como "à frente", porque sem git no tick
   não dá para saber se é ancestral) e **deploy sem backup recente** (`deploy.sem_backup`, aviso; só deploys em
   **prod**; o backup considerado é o último com `ts` até a hora do deploy, serviço de mesmo nome do projeto, contra
   o aviso de `thresholds.backup`; projeto sem nenhum backup cadastrado não alerta; resolve quando o sinal de backup
   atual volta a verde ou a régua de backup é desligada).
   Hoje não há script de deploy nem alvo `deploy` cadastrado, então nada é gravado ainda.
