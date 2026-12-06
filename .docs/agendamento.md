# Rotinas, regras e alertas (arquitetura v2, proposta)

**Status:** proposta de desenho, nada implementado. **Substitui** o desenho de 01/12/2026 (agendamento só para o z-cron). Pedido do Hil (05/12/2026): um sistema central, com regras que ele escolhe, que todos os agentes seguem e que gera notificações como uma pipe; liberdade para reescrever e descartar o que já existe, desde que a arquitetura nova seja limpa e funcional.

## Princípios

1. **Uma forma só de automatizar:** tudo que roda sem o Hil clicar é uma **rotina**. Não há timer solto por assunto.
2. **Um caminho só de executar:** a rotina nunca executa nada. Ela cria um **job** pelo mesmo fluxo de hoje (`requested → approved → running → done`). Permissão por agente, aprovação, `cwd` fixo e auditoria valem para tudo.
3. **Um portão só de regras:** todas as regras do Hil são avaliadas num único ponto, antes de o job existir.
4. **Eventos são a espinha:** todo passo grava um evento (só se acrescenta, nunca se altera). Alertas, painel e auditoria são **consumidores** desses eventos.
5. **Dados, não código:** rotinas, regras e destinos de aviso são linhas no banco, editáveis na tela. Mudar horário ou regra não exige deploy.
6. **Vocabulário fechado:** a ação da rotina é um tipo da lista do servidor, nunca comando em texto livre. A regra é de um tipo conhecido, com parâmetros validados.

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
| `routine_runs` | cada disparo: rotina, hora, decisão do portão (+ motivo), `job_id` quando criou, estado final |
| `pipeline_events` | espinha: `ts`, `kind`, `routine_id`, `job_id`, `agent`, `severity`, `detail_json` (redigido). Só `INSERT`; nenhuma rota apaga ou edita |
| `gate_rules` | regras escolhidas pelo Hil, por rotina ou globais: tipo + parâmetros (ver abaixo) |
| `notify_rules` | quando virar alerta e para quem: severidade mínima, dedupe, silêncio, canais |
| `notify_channels` | destinos: `sininho` (sempre), e canais externos cadastrados pelo Hil |
| `alerts` | recriada: um alerta por **transição** (`aberto`, `resolvido`), com `fingerprint`, contagem, `first_at`, `last_at`, lido, oculto |

A tabela `events` atual (incident/decision/note/alert por projeto) **continua** como diário do projeto. `pipeline_events` é outra coisa: telemetria da automação.

## Regras do portão (vocabulário fechado, escolhido pelo Hil)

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
| `dependencia` | outra rotina que precisa ter dado certo | `pular` |

Regra nova entra no código **uma vez** e fica disponível a todas as rotinas. Decisão do portão sempre grava o motivo em português.

## Alertas (parte da pipe)

- **Por transição, não por linha de log:** "passou a falhar" abre um alerta; "voltou ao normal" o resolve e grava `alert.resolved`.
- **Dedupe por `fingerprint`** (rotina + tipo de problema): a mesma falha repetida só incrementa a contagem. Só reavisa depois do intervalo da regra.
- **Severidade:** `info` (só histórico), `aviso` (sininho), `falha` (sininho + canais externos que o Hil escolher).
- **Silêncio:** o Hil pode silenciar uma rotina por um período; o evento continua gravado.
- **Canais externos:** cadastrados pelo Hil em `notify_channels` (por exemplo o gateway de Telegram que já roda no servidor). Segredo do canal fica no cofre; o cockpit só guarda a referência.
- **Nada de histórico migrado:** o sininho começa vazio, como decidido em 01/12/2026.

## Contrato dos agentes

Todo agente roda pelo wrapper (`agent_wrapper`) e segue o mesmo contrato:

1. avisa **início** e **fim** com resultado estruturado (estado, resumo curto, artefato);
2. envia **batimento** em execuções longas;
3. se começar e não reportar dentro do prazo da rotina, o servidor grava `run.timeout` e abre alerta;
4. nunca decide a própria aprovação: ela vem da permissão vigente do agente ou do Hil.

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

- Canais externos desejados além do sininho (Telegram, e-mail, outro).
- Prazo padrão de "timeout" por tipo de rotina.
- Se uma rotina pausada por falha deve **avisar de novo** a cada N horas ou só uma vez.
- Retenção de `pipeline_events` (sugestão: 90 dias de detalhe, resumo por dia depois).
