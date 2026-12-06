# Rotinas, regras e alertas (arquitetura v2, proposta)

**Status:** proposta de desenho, nada implementado. **Substitui** o desenho de 01/12/2026 (agendamento só para o z-cron). Pedido do Hil (05/12/2026): um sistema central, com regras que ele escolhe, que todos os agentes seguem e que gera notificações como uma pipe; liberdade para reescrever e descartar o que já existe, desde que a arquitetura nova seja limpa e funcional.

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

**Relógio único:** um timer de 1 minuto (`z-cockpit-tick`) lê as rotinas do banco. Os timers atuais do cockpit (`task-cron`, `runner`, `agent-runner`) deixam de ser relógios e viram apenas executores chamados pelo `tick` ou pelo runner.

## Modelo de dados (novo)

| Tabela | Papel |
|--------|-------|
| `routines` | a rotina: nome, dono (agente ou `servidor`), gatilho (`cron`, `intervalo`, `evento`), expressão, tipo da ação, parâmetros da ação (validados), regras (referência ao conjunto de regras), `enabled`, `paused_until`, `created_by` |
| `routine_runs` | cada disparo: rotina, hora, decisão do portão (+ motivo), `job_id` quando criou, número da tentativa, estado final |
| `pipeline_events` | espinha: `ts`, `kind`, `routine_id`, `job_id`, `agent`, `severity`, `detail_json` (redigido). Só `INSERT`; nenhuma rota apaga ou edita |
| `gate_rules` | regras de execução escolhidas pelo Hil, por rotina ou globais: tipo + parâmetros (ver abaixo) |
| `notify_rules` | regras de aviso (**a refinar**, ver Alertas) |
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
| `so_avisar` | (nenhum) | cria só o evento e o alerta, sem job |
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

Regras gerais (proposta): alerta **reconhecido** para de reavisar e de usar outros canais; **sem escalada** (Hil, 05/12/2026): não há troca automática de canal; o `critico` usa os canais da sua regra e o reaviso configurável; Telegram entre 22h e 07h só para `critico`; silêncio por rotina ou tipo, no máximo 24 h para segurança; o **resumo diário** (08h, por e-mail e sininho) junta `info` e `aviso` abertos e os resolvidos do dia.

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
| Cota de agente nas janelas **longas** (semanal e mensal; faixa 60 / 85). Janela diária e rate limit (1 min, 30 min) **não** alertam, salvo exceção por provedor (abaixo) | aviso / critico | abaixo da faixa ou reset |
| Cota **OpenRouter** (exceção): limite de 2000 requisições por dia, 1000 por conta; só existe janela diária, então ela alerta (faixa 60 / 85) **por conta**, não pelo total; o número de contas e o limite de cada uma são cadastro do Hil (hoje 2 contas de 1000; uma terceira pode entrar neste mês) | aviso / critico | abaixo da faixa ou reset do dia |
| Job esperando aprovação há mais de 4 h | aviso | aprovado ou rejeitado |
| Rotina pausada por falhas | aviso | Hil retoma |
| Relógio (`tick`) parado há mais de 5 min | critico | `tick` volta |
| Serviço ou contêiner fora do ar, disco enchendo (faixa do coletor) | critico | volta ao normal |
| Segurança: login falhando em série; acesso incomum ao cofre | critico | Hil reconhece |
| Main à frente de prod | info (só no resumo diário) | publicado |
| Deploy sem backup recente | aviso | backup ok |

### Rotinas aprovadas

- **Resumo diário** (08h): jobs que rodaram, tarefas abertas, cota, alertas abertos, o que mudou. Primeira a ligar.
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
- **Agentes:** toda execução respeita a cota (a regra de aviso 60/85 e o limite diário), usa a cadeia de fallback e nunca roda em paralelo com outro do mesmo agente.
- **Git:** o coletor só lê referências **locais** (barato, sem rede). Não há `fetch` automático nesta versão.
- **Escalonamento:** disparos com o mesmo horário (ex.: várias rotinas às 08h) são espalhados em alguns segundos, para não criar pico.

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

## Decisões em aberto (do Hil)

- Confirmar o horário de silêncio do Telegram (22h às 07h) e o do resumo diário (08h).
- Trazer as mudanças do remoto para a cópia local (`fetch` seguro): não pedido; fica fora até o Hil querer.
