---
id: cockpit.claude-quotas.get-usage
title: "Claude Code: consulta estruturada get_usage"
summary: "Pedido get_usage do cliente oficial: comando, campos por janela, limites, a coleta por texto já instalada e a cobertura do modo do runner."
kind: reference
tags: [claude, quotas, coletores]
parent: cockpit.claude-quotas
status: stable
updated: 2026-12-19
---

# Claude Code: consulta estruturada get_usage

## Contexto

Verificação da [z-cockpit#31.02](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.02). A decisão de uso está em [cockpit.claude-quotas](../claude-quotas.md).

## Consulta estruturada get_usage

Em 19/12/2026, no Claude Code 2.1.353 e na mesma conta do servidor, um `control_request` enviado pela entrada `stream-json` retornou `success`. Não houve mensagem de resposta do modelo nem de resultado de turno.

```sh
printf '%s\n' '{"type":"control_request","request_id":"u1","request":{"subtype":"get_usage","skip_behaviors":true}}' |
timeout 30s claude -p --input-format stream-json --output-format stream-json --verbose \
  --no-session-persistence --setting-sources '' --settings '{"disableAllHooks":true}' \
  --strict-mcp-config --mcp-config '{"mcpServers":{}}' --tools ''
```

| Item | Observado ou declarado nos tipos do Agent SDK |
| --- | --- |
| Janelas | `response.response.rate_limits.five_hour` e `.seven_day` (todos os modelos), cada uma com `utilization` (0 a 100 ou nulo) e `resets_at` (ISO 8601 ou nulo). |
| Disponibilidade | `rate_limits_available=false` e `rate_limits` nulo quando o limite de plano não se aplica. `rate_limits` também pode vir nulo quando a leitura está indisponível. |
| Autenticação | A sessão claude.ai do próprio cliente. Nenhuma credencial é lida pelo coletor. |
| Dados a descartar | `session`, `behaviors`, créditos, gastos e `subscription_type`. `skip_behaviors` evita a varredura dos transcritos locais e devolveu `behaviors` nulo. |
| Paridade com `/usage` | Percentuais iguais nas duas janelas. As renovações em UTC correspondem aos horários em America/Sao_Paulo do texto. |

O pedido está nos tipos publicados (`SDKControlGetUsageRequest`, em [sdk.d.ts](https://unpkg.com/@anthropic-ai/claude-agent-sdk/sdk.d.ts)). O método correspondente do SDK se chama `usage_EXPERIMENTAL_MAY_CHANGE_DO_NOT_RELY_ON_THIS_API_YET`: formato e nome podem mudar em qualquer versão. A resposta observada não informa a idade da leitura das janelas, e não há limite de frequência publicado.

## Coleta já instalada e modo do runner

O commit `d731045` instalou `deploy/bin/claude-plan.py`, chamado pelo retrato do host no máximo a cada 15 minutos. Ele lê o texto do `/usage` e guarda só os percentuais, **sem as renovações**. Em 19/12/2026, o script instalado em `/opt/z-cockpit/bin` era igual ao do repositório e `claude-plan.json` tinha as janelas de 5 horas e semanal.
O runner chama `claude -p <prompt>` com saída em texto (`server/agent_wrapper.py`), e o `statusLine` configurado na conta não grava os campos de cota. A captura passiva não cobre esse modo hoje.
