---
id: cockpit.seguranca.rotinas-alertas
title: "Segurança: rotinas, portão, alertas e entregas"
summary: "Regras de segurança das rotinas e do portão (fase 1), alertas, canais e entregas (fase 2) e lacunas fechadas em 06/12/2026. Leia ao mexer em rotinas, regras de alerta ou canais."
kind: reference
tags: [seguranca, rotinas, alertas, canais]
parent: cockpit.seguranca
status: stable
updated: 2026-12-22
---

# Segurança: rotinas, portão, alertas e entregas

## Contexto

Segurança do agendamento v2 (plano 09): quem cria rotinas, o portão de regras, alertas, canais e entregas, e as lacunas fechadas em 06/12/2026. O desenho está em [agendamento.md](../agendamento.md). Jobs em [execucao.md](execucao.md).

## Rotinas e portão (plano 09, fase 1; substitui o cron de tarefas)

O antigo `server/task_cron.py` virou a ação `despachar_tarefas` (`server/routine_dispatch.py`), disparada por uma
rotina no relógio único `python -m server.routines --tick` (timer `z-cockpit-tick`, instalado e ligado; as
unidades `z-cockpit-task-cron.*` saíram do repo). Garantias:

- **A rotina nunca executa.** O tick só lê e grava SQLite (sem rede, sem agente, sem subprocesso; a unidade tem
  `PrivateNetwork=yes`, `/run/z-vault` inacessível e roda como `zcockpit`). Jobs saem pelo mesmo caminho do
  despacho manual (`build_dispatch` + `create_dispatch_job`); quem executa é o runner.
- **Vocabulário fechado.** Ação é um tipo da lista do servidor (`despachar_tarefas`; `rodar_agente`, `script_zcron`
  e `coletor` só modeladas e recusadas), com parâmetros estritos; nunca comando em texto livre. A CHECK do banco
  também barra ação ou gatilho fora da lista. Ação, parâmetro ou regra adulterados no banco fecham o portão
  (disparo `pulou`, com o motivo); gatilho inválido no banco pausa a rotina.
- **Permissão não é reavaliada em outro lugar.** Agente sem permissão vigente nunca recebe job, nem `requested`,
  nem com `aprovacao: sempre_humana` ou `sensivel: pedir_aprovacao` (`create_dispatch_job(require_grant=True,
  force_requested=...)`). Tier, repositório, sensíveis e limite diário continuam os da permissão.
- **Escrita** de rotina, regra e padrões: só o `hil` com sessão `local` própria (mesma dependência de `run-grant`,
  `local_owner_dependency`). Agente lê rotinas e eventos, nunca cria nem altera; não há rota que escreva eventos.
- **Dois ticks ao mesmo tempo** não duplicam: reivindicação numa transação `BEGIN IMMEDIATE` curta, compare-and-set
  em `next_due_at` e `UNIQUE(routine_id, scheduled_for, attempt)`. Banco ocupado: o tick sai limpo (`busy`); disparo que o
  portão ainda não decidiu volta para a fila, sem contar como falha. Disparo largado em `processando` por mais de
  10 min: sem decisão do portão volta para a fila; com decisão é fechado como falho (a ação pode ter rodado; não
  repete).
- **Depois de parado**, cada rotina dispara uma vez só e salta para o próximo horário (sem rajada).
- **`pipeline_events` é só de acréscimo:** sem FK; trigger recusa todo `UPDATE` e todo `DELETE` de evento com menos
  de 90 dias (só a retenção apaga). `message` e `detail_json` passam por `redact()` e por máscara de chave
  (token, password, senha, secret, api_key, authorization, cookie, credential...), com limite de tamanho e
  profundidade.
- **Novas tentativas:** só falha transitória, só ação idempotente, até 3 (esperas 1, 5 e 30 min, configuráveis),
  cada uma passando de novo pelo portão e contando no limite do dia. Job `deploy` ou `restart_service` **nunca**
  repete sozinho, qualquer que seja a configuração. Cota esgotada, falha permanente e timeout sem batimento não
  repetem. N falhas finais seguidas (padrão 3) pausam a rotina; só o hil retoma.
- **Concorrência global** no runner (`claim`, dentro da transação): padrão 1 job de agente e 2 scripts, e nunca
  dois jobs do mesmo agente; o resto espera `approved`. Valor inválido em `routine_settings` cai no padrão do código.

## Alertas, canais e entregas (plano 09, fase 2)

- **Segredo de canal nunca no banco.** `channels` guarda só `secret_ref` (`z-vault://<ns>/<env>/<CHAVE>`, regex
  fechada) e `config` não secreta validada por tipo (chat_id, endereços, host SMTP). Campo extra ou valor com cara de
  segredo (token de bot, chave privada...) em qualquer campo: 422, sem ecoar o valor. O segredo é buscado no cofre
  **pela referência, na hora do envio**, só pelo passo `python -m server.notify --deliver`; nunca é gravado, logado,
  posto em evento, alerta ou resposta.
- **Erro de entrega é categoria fixa** (`telegram: HTTP 401`, `telegram: falha de rede`, `email: autenticação
  recusada`, `cofre trancado`...), nunca o texto da exceção (a URL da API do Telegram contém o token); ainda passa
  por `redact` e pela troca explícita do valor do segredo. Teste red varre todas as tabelas, o log e todas as leituras
  com um segredo sentinela.
- **Rede só fora do tick.** O tick (sem rede, sem cofre) roda os detectores e grava entregas `pendente`; quem envia
  é o passo de entrega (unidade própria `z-cockpit-notify`, instalada e ligada). A rota "testar canal" só enfileira (202): o
  processo HTTP continua sem rede (`IPAddressDeny=any`) e nenhum handler envia.
- **Canais externos nascem desligados**; o sininho existe sempre (semeado pela migração), não se apaga nem desliga
  (triggers no banco) e é único.
- **"Ciente", "Chamar agente" e dispensar exigem a mesma sessão local do hil (decisão).** Pergunta: o hil com qualquer sessão válida
  poderia reconhecer? Resposta: não. A sessão emprestada (`grant-session`) é um agente com o cookie do hil; com
  "qualquer sessão", esse agente poderia dar Ciente ou dispensar o alerta da própria falha (ou de um login em série)
  e calar o reaviso e os outros canais. Reconhecer é uma ação de silenciar, então segue a regra mais forte. Agente,
  outro humano, `stub` e sessão emprestada: 403; sem sessão: 401; CSRF (Origin de outro host ou ausente): 403.
- **Link "Ciente" das mensagens só abre a tela** (`<link_base>#/notificacoes?alerta=<id>`): sem token na URL, sem
  GET que mude estado; reconhecer exige entrar no cockpit.
- **Sem escalada:** os canais do alerta são fixados quando ele abre; o reaviso rearma as mesmas entregas
  (`UNIQUE(alert_id, channel_id)`); alerta reconhecido não reavisa nem usa outro canal.
- **Sem envio duplicado:** entrega única por par no banco; o enviador reserva a rodada (compare-and-set em
  `claim_id`, reserva de 5 min) antes de enviar; dois enviadores ao mesmo tempo mandam uma vez.
- **Corrida de ticks:** detectores, cursores e transições numa transação `BEGIN IMMEDIATE`; no máximo um alerta vivo
  por fingerprint (índice único parcial). O motor nunca consome os próprios eventos (`alert.*`).
- **Texto hostil:** resumo e mensagens são texto puro (Telegram sem `parse_mode`, e-mail `text/plain`); controle,
  CR e caracteres bidi saem; assunto do e-mail só de partes fixas (sem injeção de cabeçalho); linhas e mensagem com
  tamanho máximo. O alerta de login em série nunca traz o usuário tentado (texto do atacante; pode ser uma senha).
- **Silêncio por tipo ou rotina: no máximo 24 h** (validado na escrita; valor adulterado no banco é ignorado).
  Silêncio noturno nunca segura `critico`.
- Falha de um envio vira `falhou` (até `max_tentativas`, esperas 1/5/30 min) e nunca derruba a volta; detector com
  defeito é isolado (savepoint) e não derruba o tick.

## Lacunas fechadas em 06/12/2026 (so_avisar, exemplos, cota, disco, deploys)

- **`rotina.aviso` vem do estado, não de evento solto:** rotina ativa + regra `so_avisar` efetiva + último disparo
  decidido `so_avisar`. Um `routine.notice` gravado à mão na espinha não abre alerta. `severidade` é lista fechada
  (`info|aviso|critico`); valor adulterado no banco fecha o portão (pulou) e não alerta. A descrição da rotina entra
  no resumo só depois de `redact` e `one_line` (sem quebra de linha, sem bidi, até 300). `so_avisar` nunca cria job.
- **Comando de operador `python -m server.routines_cli seed-examples|remove-examples`** roda no servidor com o banco
  de `COCKPIT_DB`; não é rota e não muda a regra das rotas (escrita de rotina continua só do hil com sessão local;
  o autor `seed:exemplos` nem cabe num `X-Actor`). Usa o mesmo caminho de validação (`create_routine`,
  `upsert_rule`, `update_routine`), grava `created_by = seed:exemplos` e o evento `seed.examples`. Os exemplos nascem
  desligados, recebem a regra e só então ligam (falha no meio = rotina desligada, nunca dispara sem a regra). Nome
  ocupado por rotina de outra pessoa nunca é tocado; `remove-examples` só apaga `created_by = seed:exemplos`.
- **Régua única de cota e disco:** os alertas leem `thresholds` (a mesma régua do painel, só o dono humano edita);
  não há segunda faixa a manter em sincronia. Valor corrompido na régua cai no padrão de fábrica (nunca cala alerta
  por erro de leitura).
- **Deploy gravado só com dados do servidor:** projeto e ambiente vêm do alvo na allowlist (`/etc/z-cockpit/
  job-targets.json`, forma objeto), nunca do payload do job. O payload de deploy aceita `commit` (hex minúsculo,
  7..40) só quando o alvo declara `"revision": true`; sem isso o payload segue estrito (`{"target"}`) e um `commit`
  adulterado é recusado (422) na API e de novo no runner. Ambiente fora de `homol|prod`, slug inválido, chave a mais
  ou projeto inexistente = não grava (evento explica). O commit só é aceito
  na linha exata `z-cockpit-deploy-commit: <hex minúsculo 7..40>` da saída do script (a última vale); qualquer outra
  coisa vira NULL. Uma linha por job (índice único); fechamento repetido do job não grava de novo. Nada novo é
  executado e as regras de aprovação do deploy (confirmação dupla, nunca repete sozinho) não mudaram.
- **Ações fixas do relatório:** `POST /api/jobs/{id}/actions/{action_id}` é só do humano `hil` com sessão (como
  aprovar). O cliente manda só o id da ação guardada no relatório da execução; a definição fixa (`publish_front`,
  `install_cockpit`, `restart_cockpit`), o alvo, o `kind` e o commit (hex) são revalidados pelo servidor contra a
  allowlist atual e nunca vêm de texto do agente. A ação cria um job `requested` normal, que passa pelo mesmo
  runner, pela aprovação com confirmação dupla (em `deploy`/`restart_service`) e pelo registro em `deploys`. Job da
  ação ativo ou concluído bloqueia duplicata (409); os scripts `deploy/bin/publish-front.sh` e `deploy/bin/deploy.sh`
  publicam/instalam só o commit aprovado via `git archive` (nunca a árvore de trabalho).
- **Commit da main:** o coletor git lê só a ref local `refs/heads/main` (`rev-parse --verify`, mesmas proteções:
  sem hooks, sem fsmonitor, sem lock); saída fora do formato vira NULL. O detector não roda git.
- **Testes nunca tocam o banco de produção:** o `conftest` troca o padrão de `server.db` por um caminho inexistente e
  envolve `sqlite3.connect` para recusar qualquer caminho em `/opt/data/z-cockpit`, no import (nenhum
  `monkeypatch.undo()` desfaz). Teste red repete o incidente (sem `COCKPIT_DB`: tick e CLI falham em vez de abrir a
  produção).
