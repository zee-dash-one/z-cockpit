---
id: cockpit.agendamento.operacao
title: "Rotinas: execução, falhas, recursos e fases"
summary: "Contrato dos agentes, falhas e novas tentativas, retenção, telas, limites de recurso, rotina de git, segurança, o que foi descartado e as fases. Leia ao operar ou estender."
kind: reference
tags: [agendamento, rotinas, falhas, seguranca]
parent: cockpit.agendamento
status: stable
updated: 2026-12-12
---

# Rotinas: execução, falhas, recursos e fases

## Contexto

Como uma rotina se comporta em produção: o que o agente reporta, quando repete, quanto guarda, quais telas existem, como não esgotar o servidor nem as cotas, quem pode escrever e o que saiu do desenho antigo. As fases listadas aqui são o plano original; o comportamento em vigor está em [nucleo.md](nucleo.md) e [motor-alertas.md](motor-alertas.md).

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

## Padrão promover ou verificar (scripts de rotina)

Scripts que sobem algo para produção a partir do Git local do servidor (rotina `script_zcron`, ex. `promover-reserva`) usam a biblioteca shell `deploy/lib/promote-or-verify.sh` (instalada em `/opt/z-cockpit/lib/` com o restante do deploy).

**Contrato**

1. **Desejado** = árvore Git em `origin/main:<caminho>` do artefato a publicar.
2. **Registrado** = hash gravado após o último deploy bem-sucedido (arquivo de estado do projeto, ex. `ultima-arvore`).
3. **Produção** = checagens HTTP ou equivalentes definidas pelo projeto (`conferir_producao`).

**Comportamento**

- Desejado = registrado → **exit 0** (nada a fazer).
- Git local com objeto vazio/corrompido, mas desejado = registrado → repara objetos 0 byte, lê `origin` se preciso, **confere produção** → **exit 0** (não conta falha na rotina).
- Desejado ≠ registrado e pré-condições ok → roda o pipeline de promoção → grava o registrado → **exit 0**.
- **Exit 1** só quando há **pendência real** (há algo novo em `origin` para subir) e o script **não** pode promover com segurança (git irreparável, `main` local atrás da `origin`, arquivos soltos no caminho, testes/deploy falharam, produção não confere).

Jobs `deploy` do runner (commit explícito, marcador `z-cockpit-deploy-commit:`) são outro caminho; a comparação com prod fica na tabela `deploys`. Os dois compartilham a ideia: **subir ou provar que já subiu**; não alarmar por Git local quebrado se produção já está no alvo.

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
| crontab (reset de cotas) | **fica** (decisão de 12/12/2026): as 3 linhas do `agent-cron-reset.sh` continuam. Migrar pediria um job novo na allowlist que roda script, mais superfície sem ganho; revisar se um dia o reset virar job |
| `opencode-notify-api` (porta 9089) e o sininho do z-cron | **ficam** (decisão de 12/12/2026): o sininho lê as notificações gravadas pelos scripts do z-cron, dado que o cockpit não tem; os alertas do cockpit (serviço, cota, disco) são outro canal, já ligado |
| timers de outros projetos (`cubu-*`, `price-monitor-*`, `zlab-*`) | **fora da primeira versão**; entram um a um, com aprovação do Hil |

## Fases

1. **Núcleo (opus):** `routines`, `routine_runs`, `pipeline_events`, o `tick` e o portão com `janela`, `uma_por_vez`, `limite_dia`, `aprovacao`. Testes red primeiro.
2. **Alertas (opus):** `alerts` novo, `notify_rules`, dedupe, transição aberto/resolvido, sininho.
3. **Tela (sonnet):** Rotinas (lista, estado, próximo disparo, histórico), Regras, Alertas, Canais. Padrão de componentes definido pelo Hil depois.
4. **Primeira rotina:** `despachar_tarefas` (substitui o `task_cron`).
5. **Migração:** reset de cotas e os timers do cockpit, um a um, com o "sim" do Hil antes de remover qualquer agendamento antigo.
6. **Canais externos:** Telegram e outros que o Hil escolher.
7. **Fora do cockpit:** `cubu-*`, `price-monitor-*`, `zlab-*`, somente se o Hil quiser.
