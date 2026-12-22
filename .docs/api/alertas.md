---
id: cockpit.api.alertas
title: "API: alertas, canais, entregas e regras de aviso"
summary: "Leitura e escrita de alertas, canais de aviso, entregas e regras (plano 09, fase 2). Leia ao mexer em alerta ou canal pela API."
kind: reference
tags: [api, alertas, canais, entregas, agendamento]
parent: cockpit.api
status: stable
updated: 2026-12-22
---

# API: alertas, canais, entregas e regras de aviso

> **TL;DR:** Seção única com leitura (agentes leem) e escrita (só `hil` com sessão local). Use `--toc` para achar a rota.

## Contexto

O alerta nasce de um detector por transição; a entrega para fora é do passo `server.notify --deliver`. Desenho em [agendamento/motor-alertas.md](../agendamento/motor-alertas.md). Faz parte da referência da API: índice em [api.md](../api.md).

## Alertas, canais, entregas e regras de aviso (plano 09, fase 2)

Desenho em [agendamento/motor-alertas.md](../agendamento/motor-alertas.md). O alerta nasce de um **detector**
(dentro do tick, sem rede) por **transição**; a entrega para fora é do passo `python -m server.notify --deliver`.

**Leitura** (segue `COCKPIT_AUTH_READS`; agentes leem):

| Rota | Devolve |
| --- | --- |
| `GET /api/alerts?state=&severity=&kind=&include_dismissed=false&before_id=&limit=100` | `alerts` (o mais novo primeiro; `state=vivos` = aberto + reconhecido; dispensados só com `include_dismissed=true`), `live_counts` (`"aberto:aviso": n`...), `clock` (o mesmo de `/api/routines/status`) |
| `GET /api/alerts/{id}` | alerta + `deliveries` |
| `GET /api/alerts/catalog` | `kinds` (título, `oneshot`, `resolve_on_ack`, canais padrão por severidade), `detectors` (nome, tipos, modo `evento`/`estado`, onde roda), `not_implemented` (com o motivo) |
| `GET /api/alerts/settings` | `effective` e `defaults` da configuração (abaixo) |
| `GET /api/alert-channels` | canais: `id`, `kind` (`sininho`, `telegram`, `email`), `name`, `enabled`, `config` (só campos não secretos), `secret_ref` (referência `z-vault://...`, nunca o segredo) |
| `GET /api/alert-deliveries?alert_id=&channel_id=&state=&limit=` | entregas: `state` (`pendente`, `enviada`, `falhou`, `pulada`), `round` (1 = aviso, 2.. = reavisos), `attempts`, `next_attempt_at`, `sent_at`, `error` (categoria fixa), `reason` (por que pulou ou foi adiada) |
| `GET /api/notify-rules` | regras de aviso |

Alerta: `id`, `fingerprint`, `source` (detector), `kind`, `title`, `severity` (`info`, `aviso`, `critico`), `state`
(`aberto`, `reconhecido`, `resolvido`), `summary` (português, curto, sem segredo), `detail`, `count`, `oneshot`
(evento único: nasce resolvido e é entregue), `first_at`, `last_at`, `resolved_at`, `resolved_reason`, `acked_at`,
`acked_by`, `dismissed_at`, `dismissed_by`, `last_notified_at`, `reminders`, `routine_id`, `job_id`, `project`, `agent`, `task_id`.

**Escrita**: todas só do humano `hil` com sessão `local` própria, **inclusive "Ciente" e dispensar** (agente,
outro humano, `stub` e sessão emprestada **403**; sem sessão **401**; `Origin` de outro host **403**). Corpo
estrito, até 16 KB (**413**), **422** com `detail = [{"field", "message"}]` em português.

| Rota | Faz |
| --- | --- |
| `POST /api/alerts/{id}/ack` | "Ciente": `aberto → reconhecido` (tipo `resolve_on_ack`, como segurança, vai a `resolvido`); para o reaviso e pula as entregas ainda pendentes. Já resolvido: **409** |
| `POST /api/alerts/{id}/dismiss` | some do sininho; entregas pendentes viram `pulada`. Se a condição continua, o alerta fica vivo e calado (não reabre a cada minuto) e resolve quando ela acaba. Apagado 90 dias depois |
| `POST /api/alerts/{id}/task` | "Chamar agente": abre uma tarefa com o texto do alerta, ou devolve a tarefa já ligada se ela não foi descartada. Alerta sem projeto vira tarefa de servidor; com projeto cadastrado, tarefa desse projeto. Resposta: `created`, `alert`, `task`. Não despacha e não reinicia nada. Alerta inexistente: **404** |
| `POST /api/alert-channels` (201) | `{"kind": "telegram", "name": "meu-telegram", "config": {"chat_id": "-100123"}, "secret_ref": "z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN"}` ou e-mail com `config {para, de, smtp_host, smtp_porta, smtp_usuario, tls: ssl|starttls}`. Nasce **desligado** (`enabled` no corpo: 422). Valor com cara de segredo em qualquer campo: 422 sem ecoar o valor |
| `PATCH /api/alert-channels/{id}` | `name`, `config`, `secret_ref`, `enabled`. Desligar pula as entregas pendentes do canal. O sininho não se edita (422) |
| `POST /api/alert-channels/{id}/test` (202) | enfileira uma mensagem de teste só para esse canal (mesmo desligado). A rota não abre rede: o envio é do passo de entrega |
| `POST /api/notify-rules` (201) · `PATCH /api/notify-rules/{id}` · `DELETE /api/notify-rules/{id}` | `{"name": "", "severity": null, "kind": "cota.*", "routine_id": null, "agent": null, "project": null, "channels": [1, 2], "enabled": true}`. `channels` obrigatório (`[]` = só histórico). `kind` exato do catálogo ou prefixo `x.*` |
| `PUT /api/alerts/settings` | uma ou mais chaves (cada uma inteira): ver tabela |

Regra de aviso: casam severidade, tipo, rotina, agente e projeto (`null` = qualquer); vence a mais específica
(empate: menor id). Sem regra que case, vale o padrão: `info` nenhum canal (histórico e resumo), `aviso` sininho,
`critico` sininho + Telegram; publicação em prod concluída e homol falhou: sininho + Telegram; resumo diário: os
canais de `resumo_diario.canais`. O conjunto de canais é fixado **quando o alerta abre**: o reaviso rearma só essas
entregas (sem escalada para outro canal).

| Chave de `alert_settings` | Padrão | O que é |
| --- | --- | --- |
| `reaviso` | `{"aviso": 24, "critico": 4, "por_tipo": {}}` | horas entre reavisos enquanto aberto (1..168 ou `null` = nunca); `por_tipo` vence a severidade. `info` nunca |
| `silencio_noturno` | `{"ligado": true, "inicio": "22:00", "fim": "06:00", "fuso": "America/Sao_Paulo", "canais": ["telegram"]}` | nesses canais, só `critico` sai; o resto é adiado para o fim do silêncio |
| `silencios` | `{"itens": []}` | `[{"tipo" OU "rotina_id", "ate"}]`: canais externos pulados até `ate`, **no máximo 24 h** a partir de agora (segurança; o banco adulterado com mais que isso é ignorado) |
| `resumo_diario` | `{"canais": ["sininho", "email"]}` | tipos de canal do resumo |
| `quota_alert_windows` | `{"padrao": ["weekly", "monthly"], "por_provedor": {"openrouter": ["daily"]}}` | janelas de cota que alertam, por provedor (1m e 30m nunca). A **faixa** é a régua do usuário (`/api/settings/thresholds`, sinal `quota`): não há faixa própria dos alertas (a chave `quota_faixa` saiu em 06/12/2026: enviar dá 422 "campo desconhecido"; linha antiga no banco é ignorada) |
| `quota_contas` | `{"provedores": {}}` | contas por provedor: `{"openrouter": {"unidade": "requests", "contas": [{"nome": "a", "limite": 1000}]}}`; a linha de `quotas` da conta é `openrouter-a:requests`. Quem grava as linhas é o coletor `ninerouter` (uma por conta **ativa** do 9router, nome em minúsculas, limite do cadastro ou 1000); conta ativa fora do cadastro também alerta, com o limite que o coletor gravou. Conta que deixa de estar ativa recebe uma linha "encerrada" (`used` e `lim` nulos), que `/api/infra` e `/api/agents/overview` omitem |
| `tarefas` | `{"alta_sem_responsavel_dias": 3, "em_andamento_parada_dias": 7, "bloqueada_parada_dias": 7}` | prazos de "tarefa em danger" |
| `prazos` | `{"aprovacao_horas": 4, "relogio_parado_min": 5, "login_falhas": 10, "login_janela_min": 15}` | job esperando aprovação, relógio parado, login em série |
| `entrega` | `{"max_tentativas": 3, "esperas_min": [1, 5, 30], "timeout_s": 10, "lote": 20, "link_base": null}` | envio; `link_base` (https, sem consulta) monta o link "abrir no cockpit" das mensagens |

Detectores e tipos acrescentados em 06/12/2026 (fechando as lacunas das fases 1 e 2):

| Tipo | Severidade | Abre quando | Resolve quando |
| --- | --- | --- | --- |
| `rotina.aviso` | a da regra `so_avisar` | rotina ativa com `so_avisar` efetiva cujo último disparo decidido foi `so_avisar` | a rotina é pausada, desligada ou apagada, a regra sai ou é desligada, ou o último disparo decidido não foi `so_avisar` (ex.: pulou pela janela) |
| `disco.enchendo` | aviso (amarelo) / critico (vermelho) | disco do último retrato do host (`infra_samples.disks_json`) na faixa `thresholds.disk` | volta abaixo do aviso (coletor `infra` sem dado ou disco `null`: mantém) |
| `git.main_a_frente_de_prod` | info (só histórico e resumo) | `git_state.main_commit` diferente do `deploys.commit_sha` do último deploy ok em prod | publicado (mesmo commit; curto x longo por prefixo). Sem commit de prod ou git parado: mantém |
| `deploy.sem_backup` | aviso | deploy novo em prod e o último backup do serviço de mesmo nome **até a hora do deploy** está vazio ou além do aviso de `thresholds.backup` | sinal de backup atual verde ou régua `backup` desligada. Projeto sem backup cadastrado não alerta |

O link das mensagens externas é `<link_base>#/notificacoes?alerta=<id>`: **só abre a tela**. Não há token na URL,
nenhum GET muda estado e o "Ciente" exige entrar no cockpit (sessão local do hil).
