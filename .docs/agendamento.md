# Rotinas, regras e alertas (arquitetura v2, proposta)

**Status:** fase 1 (núcleo) implementada em 05/12/2026, com a ação `despachar_tarefas` (fase 4) já pronta; fase 2
(alertas, canais, entregas, servidor) implementada em 05/12/2026, incluindo os adaptadores Telegram e e-mail da fase
6 (canais nascem desligados); lacunas das fases 1 e 2 fechadas em 06/12/2026 (ver
[Lacunas fechadas](#lacunas-fechadas-06122026)). Nada instalado nem ligado (timers `z-cockpit-tick` e `z-cockpit-notify` versionados,
exigem o "sim" do Hil). Decisões nas seções [Implementação da fase 1](#implementação-da-fase-1-05122026) e
[Implementação da fase 2](#implementação-da-fase-2-05122026). **Substitui** o desenho de 01/12/2026 (agendamento só para o z-cron). Pedido do Hil (05/12/2026): um sistema central, com regras que ele escolhe, que todos os agentes seguem e que gera notificações como uma pipe; liberdade para reescrever e descartar o que já existe, desde que a arquitetura nova seja limpa e funcional.

## Princípios

1. **Uma forma só de automatizar:** tudo que roda sem o Hil clicar é uma **rotina**. Não há timer solto por assunto.
2. **Um caminho só de executar:** a rotina nunca executa nada. Ela cria um **job** pelo mesmo fluxo de hoje (`requested → approved → running → done`). Permissão por agente, aprovação, `cwd` fixo e auditoria valem para tudo.
3. **Um portão só de regras:** todas as regras do Hil são avaliadas num único ponto, antes de o job existir.
4. **Eventos são a espinha:** todo passo grava um evento (só se acrescenta, nunca se altera). Alertas, painel e auditoria são **consumidores** desses eventos.
5. **Dados, não código:** rotinas, regras e destinos de aviso são linhas no banco, editáveis na tela. Mudar horário ou regra não exige deploy.
6. **Vocabulário fechado:** a ação da rotina é um tipo da lista do servidor, nunca comando em texto livre. A regra é de um tipo conhecido, com parâmetros validados.
7. **Fixo e scriptado:** o que dá para fazer com script determinístico **não usa agente**. Agente (que gasta cota) só entra quando a tarefa exige julgamento; a rotina declara qual dos dois é.

## Glossário (nomes oficiais)

| Nome na tela | Nome no código | O que é |
|--------------|----------------|---------|
| **Rotina** | `routine` | o agendamento. "Cron" é só um tipo de gatilho |
| **Disparo** | `routine_run` | cada vez que uma rotina venceu, tendo rodado ou não |
| **Regra de execução** | `gate_rule` | o que o portão confere antes de criar o job |
| **Evento** | `pipeline_event` | cada passo registrado |
| **Alerta** | `alert` | um problema aberto, que depois é resolvido |
| **Canal** | `channel` | sininho, Telegram, e-mail |
| **Regra de aviso** | `notify_rule` | quando um alerta vai para qual canal |
| **Entrega** | `delivery` | o envio de um alerta por um canal |
| **Tentativa** | `attempt` | nova execução depois de uma falha |

## Fluxo (a "pipe")

```
tick (1 min) → rotinas vencidas → PORTÃO → job → runner → resultado
        │              │            │       │       │         │
        └──────────────┴────────────┴───────┴───────┴─────────┴──► pipeline_events
                                                                        │
                                                         regras de aviso (dedupe, severidade)
                                                                        │
                                                       alertas (sininho) + canais externos
```

| Etapa | O que acontece | Evento gravado |
|-------|----------------|----------------|
| Vencida | o `tick` acha rotinas cujo gatilho venceu e que não estão pausadas | `routine.due` |
| Portão | avalia as regras da rotina; decide `executar`, `pedir aprovação` ou `pular` | `gate.passed`, `gate.queued`, `gate.skipped` (com o motivo) |
| Job | cria o job pelo caminho da permissão do agente | `job.created` |
| Execução | o runner executa; o wrapper do agente reporta início, fim e resultado | `run.started`, `run.succeeded`, `run.failed`, `run.timeout` |
| Aviso | as regras de aviso olham os eventos novos | `alert.raised`, `alert.resolved` |

**Relógio único:** um timer de 1 minuto (`z-cockpit-tick`) lê as rotinas do banco. O `task-cron` saiu (virou a ação `despachar_tarefas`). Os timers `runner` e `agent-runner` continuam por enquanto: são executores de jobs `approved`, não relógios de assunto (ver a implementação).

## Modelo de dados (novo)

| Tabela | Papel |
|--------|-------|
| `routines` | a rotina: nome, dono (agente ou `servidor`), gatilho (`cron`, `intervalo`, `evento`), expressão, tipo da ação, parâmetros da ação (validados), regras (referência ao conjunto de regras), `enabled`, `paused_until`, `created_by` |
| `routine_runs` | cada disparo: rotina, hora, decisão do portão (+ motivo), `job_id` quando criou, número da tentativa, estado final |
| `pipeline_events` | espinha: `ts`, `kind`, `routine_id`, `job_id`, `agent`, `severity`, `detail_json` (redigido). Só `INSERT`; nenhuma rota apaga ou edita |
| `gate_rules` | regras de execução escolhidas pelo Hil, por rotina ou globais: tipo + parâmetros (ver abaixo) |
| `notify_rules` | regras de aviso (casam severidade, tipo, rotina, agente, projeto; padrão global no código) |
| `channels` | canais cadastrados pelo Hil: `sininho` (sempre existe), Telegram, e-mail |
| `deliveries` | um envio por alerta e canal (único por par), com estado, tentativas e erro |
| `alerts` | recriada: um alerta por **transição**, com `fingerprint`, contagem, `first_at`, `last_at` e estado (ver Alertas) |

A tabela `events` atual (incident/decision/note/alert por projeto) **continua** como diário do projeto. `pipeline_events` é outra coisa: telemetria da automação.

## Regras de execução (vocabulário fechado, escolhido pelo Hil)

Cada regra tem tipo e parâmetros validados; o Hil liga, desliga e ajusta na tela. Primeira lista:

| Tipo | Parâmetros | Efeito quando barra |
|------|------------|---------------------|
| `janela` | horário inicial e final, dias da semana, fuso | `pular` |
| `uma_por_vez` | (nenhum) | `pular` se a rotina ainda tem job aberto |
| `limite_dia` | inteiro ou sem limite | `pular` |
| `pausa_por_falha` | N falhas seguidas | `pular` até o Hil retomar (gera alerta) |
| `aprovacao` | `automatica_por_permissao`, `sempre_humana` | `pedir aprovação` |
| `so_avisar` | `severidade` (`info`, `aviso` padrão, `critico`) | cria só o evento e o alerta `rotina.aviso`, sem job |
| `sensivel` | `bloquear`, `pedir_aprovacao` | trata segurança, deploy e cofre (mesma lista de palavras da permissão) |
| `recursos` | limites de carga, memória livre e disco | `pular` (com o motivo) |
| `dependencia` | outra rotina que precisa ter dado certo | `pular` |

Regra nova entra no código **uma vez** e fica disponível a todas as rotinas. Decisão do portão sempre grava o motivo em português.

## Alertas (parte da pipe)

**Fechado:**

- **Por transição, não por linha de log:** "passou a falhar" abre um alerta; "voltou ao normal" o resolve (`alert.raised`, `alert.resolved`).
- **Estado do alerta** (um só, para todos os canais): `aberto → reconhecido → resolvido`, e `dispensado` à parte. O Hil reconhece com "Ciente" no sininho ou pelo link que vai nas mensagens externas.
- **Estado da entrega** (um por canal): `pendente → enviada | falhou | pulada`, com tentativas e erro. Telegram e e-mail confirmam só a **entrega**, nunca a leitura. "Lido" vale só para o sininho e para o "Ciente".
- **Sem aviso repetido:** a entrega é única por alerta e canal. Alerta reconhecido não dispara outros canais.
- **Canais não são por tarefa:** a escolha do canal é da regra de aviso (e há um padrão global). Uma tarefa herda o que a rotina dela definir.
- **Canais:** sininho, Telegram e e-mail. Segredo de canal fica no cofre; o cockpit guarda só a referência.
- **Sem histórico migrado:** o sininho começa vazio.

**Refinamento (Hil, 05/12/2026: "quero refinar sim"):** catálogo aprovado; valores abaixo são **proposta inicial**, todos editáveis pelo Hil (limiares são do usuário, nunca fixos no código).

### Severidade e canais

| Severidade | Canais | Reaviso enquanto aberto |
|------------|--------|-------------------------|
| `info` | só histórico e resumo diário | nunca |
| `aviso` | sininho | a cada 24 h |
| `critico` | sininho + Telegram | a cada 4 h, até o Hil reconhecer |

**Reaviso configurável (Hil, 05/12/2026):** os intervalos acima são o padrão inicial; cada um é editável pelo Hil na tela Notificações, por severidade e por tipo de alerta. **Quais janelas de cota alertam** também é configuração por provedor (`quota_alert_windows`); padrão: semanal e mensal; exceção OpenRouter: diária.

Regras gerais (proposta): alerta **reconhecido** para de reavisar e de usar outros canais; **sem escalada** (Hil, 05/12/2026): não há troca automática de canal; o `critico` usa os canais da sua regra e o reaviso configurável; Telegram entre 22h e 06h só para `critico` (horário do Hil, configurável); silêncio por rotina ou tipo, no máximo 24 h para segurança; o **resumo diário** (07h, por e-mail e sininho, horário configurável) junta `info` e `aviso` abertos e os resolvidos do dia.

### Catálogo de alertas (aprovado) com valores propostos

| Alerta | Severidade | Resolve quando |
|--------|-----------|----------------|
| Publicação em **prod** concluída | aviso (+ Telegram) | imediato (evento único) |
| Publicação em **prod** falhou | critico | próxima publicação ok |
| Publicação em **homol** concluída / falhou | aviso / aviso (+ Telegram) | idem |
| Tarefa em **danger** (alta sem responsável há N dias; em andamento parada há N dias; bloqueada por dependência parada) | aviso | tarefa muda de estado |
| Cofre: broker fora do ar | critico | broker responde |
| Cofre: trancado enquanto uma rotina precisa dele (trancar após 15 min é normal e **não** alerta) | aviso | destrancado |
| Backup atrasado (faixa aviso / perigo) | aviso / critico | backup ok |
| Certificado perto de vencer (faixa aviso / perigo) | aviso / critico | renovado |
| Cota de agente nas janelas **longas** (semanal e mensal; faixa da régua do usuário, `thresholds.quota`). Janela diária e rate limit (1 min, 30 min) **não** alertam, salvo exceção por provedor (abaixo) | aviso / critico | abaixo da faixa ou reset |
| Cota **OpenRouter** (exceção): limite de 2000 requisições por dia, 1000 por conta; só existe janela diária, então ela alerta (faixa da régua do usuário) **por conta**, não pelo total; o número de contas e o limite de cada uma são cadastro do Hil (hoje 2 contas de 1000; uma terceira pode entrar neste mês) | aviso / critico | abaixo da faixa ou reset do dia |
| Job esperando aprovação há mais de 4 h | aviso | aprovado ou rejeitado |
| Rotina pausada por falhas | aviso | Hil retoma |
| Relógio (`tick`) parado há mais de 5 min | critico | `tick` volta |
| Serviço ou contêiner fora do ar | critico | volta ao normal |
| Disco enchendo (faixa `thresholds.disk`, padrão 80 / 90) | aviso / critico | abaixo do aviso |
| Rotina com a regra `so_avisar` disparou | a da regra (info / aviso / critico) | rotina para de só avisar, pausada, desligada ou apagada |
| Segurança: login falhando em série; acesso incomum ao cofre | critico | Hil reconhece |
| Main à frente de prod | info (só no resumo diário) | publicado |
| Deploy sem backup recente | aviso | backup ok |

### Rotinas aprovadas

- **Resumo diário** (07h): jobs que rodaram, tarefas abertas, cota, alertas abertos, o que mudou. Primeira a ligar.
- **Teste de restauração do backup** (mensal), **revisão semanal** de projetos parados ou sem próxima ação, **lembrete de rotação de segredos**, **limpeza** de eventos com mais de 90 dias.
- **Atualização diária dos repos com commit na main:** **em aberto** (o Hil ainda não decidiu o que "atualizar" significa; se for trazer mudanças às cópias locais, só atualização segura: nunca repo com alteração não commitada, nunca merge nem push).

## Contrato dos agentes

Todo agente roda pelo wrapper (`agent_wrapper`) e segue o mesmo contrato:

1. avisa **início** e **fim** com resultado estruturado (estado, resumo curto, artefato);
2. envia **batimento** em execuções longas;
3. se começar e não reportar dentro do prazo da rotina, o servidor grava `run.timeout` e abre alerta;
4. nunca decide a própria aprovação: ela vem da permissão vigente do agente ou do Hil.

## Falhas e novas tentativas

A falha é classificada primeiro, porque cada tipo pede uma reação:

| Tipo | Exemplo | Reação |
|------|---------|--------|
| **Transitória** | timeout, rede, limite de uso do agente | nova tentativa com espera crescente: 1 min, 5 min, 30 min |
| **Cota esgotada** | o agente bateu o limite | não insiste: espera o reset ou passa ao próximo agente da cadeia de fallback existente |
| **Permanente** | erro de lógica, permissão negada, saída ≠ 0 repetida | sem nova tentativa; abre alerta |

Regras fixas:

- no máximo **3 tentativas** por disparo;
- só ação marcada como **idempotente** repete sozinha; deploy e reinício de serviço **nunca** repetem sozinhos;
- cada tentativa conta no limite do dia e grava `run.retry_scheduled`;
- N falhas seguidas **pausam** a rotina e abrem alerta; só o Hil retoma (regra `pausa_por_falha`);
- tentativas e esperas têm padrão global e o Hil muda por rotina.

## Retenção

- `pipeline_events`: **90 dias**.
- Alertas: ficam até o Hil **dispensar**; os dispensados somem do sininho na hora e são apagados após 90 dias.

## Telas (CRUD novo)

| Tela | Faz |
|------|-----|
| **Rotinas** (gestão de crons) | criar, editar, pausar, retomar e apagar rotinas; ver próximo disparo, histórico de disparos e tentativas; editar as regras de execução de cada uma |
| **Notificações** | alertas (reconhecer, dispensar), canais (cadastrar, testar, desligar) e regras de aviso |

O padrão de componentes das duas telas será definido pelo Hil depois; elas nascem com os componentes atuais.

## Recursos e desempenho

O sistema precisa ser leve e não pode esgotar o servidor nem as cotas dos agentes. Pedido do Hil: tudo o mais **fixo e scriptado** possível.

- **Padrão de timeout:** **30 minutos sem batimento** (não duração total). Tarefa longa que continua reportando nunca estoura. Valor global, com ajuste por rotina.
- **`tick` leve:** só lê e grava SQLite; não faz E/S pesada, não chama rede nem agente. Meta: terminar bem abaixo de 1 segundo; se passar de 5 s, grava evento de aviso.
- **Concorrência global:** no máximo **1 job de agente** por vez e um número pequeno de scripts em paralelo (valores do Hil, padrão 1 e 2). O resto espera na fila; ninguém é descartado.
- **Regra `recursos`** (regra de execução): o portão pula o disparo se a carga do servidor, a memória livre ou o disco passarem do limite do Hil, e grava o motivo.
- **Contenção no systemd:** o `tick` e o runner rodam com `CPUQuota`, `MemoryMax` e `Nice` baixos; um job fora de controle não derruba o servidor.
- **Agentes:** toda execução respeita a cota (a faixa da régua do usuário e o limite diário), usa a cadeia de fallback e nunca roda em paralelo com outro do mesmo agente.
- **Git:** o coletor só lê referências **locais** (barato, sem rede). Não há `fetch` automático nesta versão.
- **Escalonamento:** disparos com o mesmo horário (ex.: várias rotinas às 07h) são espalhados em alguns segundos, para não criar pico.

## Rotina de git (evento `git.main_changed`)

Quando o coletor percebe que o último commit da `main` de um projeto mudou, ele grava `git.main_changed`. A rotina fixa (script, sem agente) então atualiza o que o cockpit sabe do projeto (último commit, sinal de commit recente, resumo) e, se a main passou do que está em prod, registra isso no resumo diário. Trazer mudanças do remoto para a cópia local **não** faz parte desta versão.

## Segurança

- Escrita de rotina, regra, canal e permissão: só o `hil` com sessão local (mesma regra do cofre e da permissão por agente).
- Agente lê as próprias rotinas e eventos; não cria nem altera rotina.
- `pipeline_events` é append-only; `detail_json` passa pela mesma redação de segredos dos logs.
- O `tick` roda como `zcockpit`, sem rede e sem acesso ao cofre.
- Cada tipo de ação nova exige teste red (escalada, repetição, corrida entre dois `tick`, regra bypassada).

## O que fica, o que é reescrito e o que é descartado

| Item | Destino |
|------|---------|
| `jobs`, `agent_runs`, `agent_wrapper`, `runner` | **ficam** (caminho único de execução) |
| `agent_run_grants` e a avaliação da permissão | **ficam**; viram a regra `aprovacao` do portão |
| `task_cron` (fase 3 do plano 40) | **reescrito** como a rotina `despachar_tarefas`; a lógica de seleção é reaproveitada |
| tabelas `schedules` e `alerts` atuais | **descartadas** (vazias, sem uso); substituídas por `routines` e `alerts` novos |
| timers `z-cockpit-task-cron`, `runner`, `agent-runner` | **substituídos** pelo `tick` (um só relógio) |
| timers `z-cockpit-collect`, `host-snapshot`, `backup` | **entram como rotinas** na migração, uma a uma |
| crontab (reset de cotas) | **migra** para rotinas, depois de conferido; só então a linha sai |
| `opencode-notify-api` (porta 9089) e o sininho do z-cron | **desativados** na troca; o portal passa a ler o alerta do cockpit |
| timers de outros projetos (`cubu-*`, `price-monitor-*`, `zlab-*`) | **fora da primeira versão**; entram um a um, com aprovação do Hil |

## Fases

1. **Núcleo (opus):** `routines`, `routine_runs`, `pipeline_events`, o `tick` e o portão com `janela`, `uma_por_vez`, `limite_dia`, `aprovacao`. Testes red primeiro.
2. **Alertas (opus):** `alerts` novo, `notify_rules`, dedupe, transição aberto/resolvido, sininho.
3. **Tela (sonnet):** Rotinas (lista, estado, próximo disparo, histórico), Regras, Alertas, Canais. Padrão de componentes definido pelo Hil depois.
4. **Primeira rotina:** `despachar_tarefas` (substitui o `task_cron`).
5. **Migração:** reset de cotas e os timers do cockpit, um a um, com o "sim" do Hil antes de remover qualquer agendamento antigo.
6. **Canais externos:** Telegram e outros que o Hil escolher.
7. **Fora do cockpit:** `cubu-*`, `price-monitor-*`, `zlab-*`, somente se o Hil quiser.

## Implementação da fase 1 (05/12/2026)

Código: `server/routines.py` (tick, disparos, tentativas, eventos, padrões), `server/gate.py` (portão),
`server/cronexpr.py` (cron de 5 campos), `server/routine_dispatch.py` (ação `despachar_tarefas`),
`server/api_routines.py` (rotas). Testes: `tests/blue|red/test_routines_*`, `test_despachar_tarefas_*`.
Contrato em [api.md](api.md), garantias em [seguranca.md](seguranca.md), tabelas em [modelo-dados.md](modelo-dados.md).

Decisões tomadas na implementação (o Hil pode mudar qualquer uma):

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
   Os timers `runner` e `agent-runner` continuam como executores; tirá-los é a fase 5 (migração), com o "sim".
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

## Implementação da fase 2 (05/12/2026)

Código: `server/alerts.py` (motor, catálogo, configuração, canais, regras, resumo), `server/alert_detectors.py`
(registro de detectores), `server/notify.py` (passo de entrega), `server/api_alerts.py` (rotas). Testes:
`tests/blue/test_alerts_blue.py`, `tests/red/test_alerts_attack.py`. Contrato em [api.md](api.md), garantias em
[seguranca.md](seguranca.md), tabelas em [modelo-dados.md](modelo-dados.md).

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
quatro desta lista original foram implementados em 06/12/2026 (ver [Lacunas fechadas](#lacunas-fechadas-06122026)).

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

## Lacunas fechadas (06/12/2026)

Código: `server/gate.py` (`so_avisar` com severidade), `server/alert_detectors.py` (4 detectores novos, cota pela
régua), `server/thresholds.py` (sinal `disk`), `server/runner.py` e `server/jobs_core.py` (gravação de `deploys`),
`server/collectors/git.py` (commit da main), `server/routines_cli.py` (exemplos). Testes:
`tests/blue|red/test_alerts_gaps_*`, `tests/blue|red/test_routines_examples_*`, `tests/red/test_db_guard_attack.py`
(todos escritos antes do código).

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
7. **Guarda do banco de produção nos testes** (incidente de 05/12/2026): ver [seguranca.md](seguranca.md).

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
