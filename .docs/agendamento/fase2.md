---
id: cockpit.agendamento.fase2
title: "Implementação da fase 2 (05/12/2026)"
summary: "Alertas, canais, entregas e detectores implementados; onde roda cada passo e as decisões da fase 2 (inclui o coletor OpenRouter por conta). Leia ao mexer em alerts.py ou notify.py."
kind: decision
tags: [agendamento, alertas, canais, decisao]
parent: cockpit.agendamento
status: stable
updated: 2026-12-06
---

# Implementação da fase 2 (05/12/2026)

## Contexto

Fase 2 (alertas, canais, entregas, servidor) implementada em 05/12/2026, incluindo os adaptadores Telegram e e-mail da fase 6 (canais nascem desligados). Aqui: código, onde roda o quê, detectores e as decisões. As lacunas fechadas depois estão em [lacunas.md](lacunas.md).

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
(`derive.py` e faixas do usuário), serviço e contêiner fora (último `infra_samples` e detalhe do coletor `docker`),
cota de agente e login falhando em série (`login_attempts`).

**Não implementados** (motivo também no catálogo): acesso incomum ao cofre (sem definição nem fonte). Os outros
quatro desta lista original foram implementados em 06/12/2026 (ver [Lacunas fechadas](lacunas.md)).

## Decisões

Decisões (o Hil pode mudar qualquer uma):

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
8. **Cota:** ~~faixa própria dos alertas (`quota_faixa`, 60/85)~~ **corrigido em 06/12/2026:** havia duas faixas
   (a dos alertas e a da régua do usuário, override do Hil 50/85); agora só a régua (`thresholds.quota`). Janelas por
   provedor continuam em `quota_alert_windows`.
9. **OpenRouter por conta (proposta de cadastro mínimo):** `quota_contas = {"openrouter": {"unidade": "requests",
   "contas": [{"nome": "a", "limite": 1000}, {"nome": "b", "limite": 1000}]}}` e uma linha de `quotas` por conta com
   provider `openrouter-<conta>:requests` (cabe na regex do coletor), janela `daily`. O limite é o do cadastro (nunca o
   total); o total `openrouter:requests` não alerta; conta fora do cadastro não alerta. **Atualização (06/12/2026):** o coletor `ninerouter`
   grava essas linhas (ver item 13) e conta ATIVA fora do cadastro agora entra, com o limite que o coletor gravou
   (cadastro `quota_contas` se houver, senão 1000); o total continua sem alertar.
13. **OpenRouter por conta: fonte e coletor (Hil, 06/12/2026; implementado, NÃO instalado).** O uso real fica no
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
      `AUTO_ACCOUNT_PROVIDERS` (`openrouter`); 60/85 vêm da régua `thresholds.quota` (nunca fixos). Os demais
      provedores seguem como antes.
10. **Login em série:** 10 falhas em 15 min (proposta, configurável), `critico`, resolve só com o Ciente; o resumo
    traz número de falhas e de IPs, nunca o usuário tentado.
11. **Tarefa em danger:** "há N dias" é medido por `tasks.updated_at` (última mudança): 3 dias para alta sem
    responsável, 7 para em andamento parada e para dependência parada (proposta, configurável).
12. **Resumo diário** é a ação `resumo_diario` (script fixo, sem agente): grava um alerta `info` de evento único com
    seções (alertas info/aviso abertos, resolvidos do dia, jobs em 24 h, tarefas, cota, mudanças do dia) e entrega
    nos canais de `resumo_diario.canais`. Um por dia local; o horário (7h) é o cron da rotina, que o Hil cria.
13. **Tick ok** = a volta das rotinas não ficou presa em banco ocupado; só então o batimento é gravado.
