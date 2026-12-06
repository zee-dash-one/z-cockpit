---
id: cockpit.agendamento.desenho
title: "Rotinas: princípios, fluxo e modelo de dados"
summary: "Os sete princípios, os nomes oficiais (rotina, disparo, portão, evento, alerta), a pipe e as tabelas novas. Leia antes de mexer em qualquer parte das rotinas."
kind: reference
tags: [agendamento, rotinas, eventos, modelo-dados]
parent: cockpit.agendamento
status: stable
updated: 2026-12-06
---

# Rotinas: princípios, fluxo e modelo de dados

## Contexto

O núcleo conceitual da arquitetura v2: por que tudo que roda sozinho é uma **rotina**, que nunca executa (cria job), passa por **um portão** de regras e grava **eventos** que alimentam alertas. Termos aqui são os oficiais na tela e no código. Regras e alertas em [regras-alertas.md](regras-alertas.md); execução, falhas e fases em [operacao.md](operacao.md).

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
