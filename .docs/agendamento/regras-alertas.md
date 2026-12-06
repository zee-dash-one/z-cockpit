---
id: cockpit.agendamento.regras-alertas
title: Regras de execução e alertas
summary: "Vocabulário fechado de regras do portão, estados de alerta e entrega, severidade e canais, catálogo aprovado e rotinas aprovadas. Leia ao criar regra, alerta ou canal."
kind: reference
tags: [agendamento, portao, alertas, canais]
parent: cockpit.agendamento
status: stable
updated: 2026-12-06
---

# Regras de execução e alertas

## Contexto

O que o portão confere antes de criar um job (tipos fechados de regra, com parâmetros) e como um problema vira alerta (por transição, um estado por alerta e um por entrega). Valores marcados como proposta são do Hil e editáveis na tela. Implementação e decisões em [fase1.md](fase1.md), [fase2.md](fase2.md) e [lacunas.md](lacunas.md).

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
