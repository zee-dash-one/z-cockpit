---
id: cockpit.claude-quotas.get-usage
title: "Claude Code: consulta estruturada get_usage"
summary: "Pedido get_usage do cliente oficial: comando, campos por janela, limites, a coleta por texto já instalada e a cobertura do modo do runner."
kind: reference
tags: [claude, quotas, coletores]
parent: cockpit.claude-quotas
status: stable
updated: 2026-12-22
---

# Claude Code: consulta estruturada get_usage

## Contexto

Verificação da [z-cockpit#31.02](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.02). A decisão de uso está em [cockpit.claude-quotas](../claude-quotas.md).

## Consulta estruturada get_usage

Em 19/12/2026, no Claude Code 2.1.353 e na mesma conta do servidor, um `control_request` enviado pela entrada `stream-json` retornou `success`. Não houve mensagem de resposta do modelo nem de resultado de turno.

Em 21/12/2026, a mesma consulta foi repetida no Claude Code 2.1.354, na conta Pro do servidor: uma única linha `control_response`, sem resposta do modelo ou resultado de turno; `session.total_cost_usd=0`, `total_api_duration_ms=0` e `model_usage` vazio. A leitura textual do `/usage` no mesmo minuto manteve percentuais iguais nas duas janelas e a renovação semanal coincidente (UTC convertido para America/Sao_Paulo).

```sh
printf '%s\n' '{"type":"control_request","request_id":"u1","request":{"subtype":"get_usage","skip_behaviors":true}}' |
timeout 30s claude -p --input-format stream-json --output-format stream-json --verbose \
  --no-session-persistence --setting-sources '' --settings '{"disableAllHooks":true}' \
  --strict-mcp-config --mcp-config '{"mcpServers":{}}' --tools ''
```

| Item | Observado ou declarado nos tipos do Agent SDK |
| --- | --- |
| Janelas | `response.response.rate_limits.five_hour` e `.seven_day` (todos os modelos), cada uma com `utilization` (0 a 100 ou nulo) e `resets_at` (ISO 8601 ou nulo). Na 2.1.354, a janela de sessão inativa veio com `utilization=0`, `resets_at` nulo e a entrada correspondente em `limits` com `is_active=false`. |
| Disponibilidade | `rate_limits_available=false` e `rate_limits` nulo quando o limite de plano não se aplica. `rate_limits` também pode vir nulo quando a leitura está indisponível. |
| Autenticação | A sessão claude.ai do próprio cliente. Nenhuma credencial é lida pelo coletor. |
| Dados a descartar | `session`, `behaviors`, créditos, gastos e `subscription_type`. `skip_behaviors` evita a varredura dos transcritos locais e devolveu `behaviors` nulo. Na 2.1.354, `rate_limits` trouxe ainda `limits`, `seven_day_breakdown`, `model_scoped`, `extra_usage`, `spend`, `meter` e outras chaves. Ler só uma lista fechada: `five_hour` e `seven_day` (`utilization` e `resets_at`), descartando o restante. |
| Paridade com `/usage` | Percentuais iguais nas duas janelas em 2.1.353 e 2.1.354. As renovações em UTC correspondem aos horários em America/Sao_Paulo do texto. |

O pedido está nos tipos publicados (`SDKControlGetUsageRequest`, em [sdk.d.ts](https://unpkg.com/@anthropic-ai/claude-agent-sdk/sdk.d.ts)). O método correspondente do SDK se chama `usage_EXPERIMENTAL_MAY_CHANGE_DO_NOT_RELY_ON_THIS_API_YET`: formato e nome podem mudar em qualquer versão. Na 2.1.354, `seven_day_breakdown` trouxe `as_of` (instante próximo ao da resposta), `window_started_at` e linhas por superfície (`claude_code`, `chat`, `cowork`, `other`). `as_of` não foi validado como idade da leitura; até prova em contrário, usar o instante local da coleta. A lista `limits` traz `kind` `session`/`weekly_all`, `percent`, `resets_at` e `is_active`, mas os nomes podem mudar. A resposta observada não informa a idade das janelas, e não há limite de frequência publicado.

## Coleta já instalada e modo do runner

O commit `d731045` instalou `deploy/bin/claude-plan.py`, chamado pelo retrato do host no máximo a cada 15 minutos. Ele lê o texto do `/usage` e guarda só os percentuais, **sem as renovações**. Em 21/12/2026, o script instalado em `/opt/z-cockpit/bin` continuava igual ao do repositório e `claude-plan.json` recente tinha só `5h` e `weekly`, sem renovações. Na 2.1.354, o texto do `/usage` passou a trazer também seções "What's contributing to your usage?"; o parser atual casa só os rótulos exatos das duas janelas e continua lendo os percentuais.
O runner chama `claude -p <prompt>` com saída em texto (`server/agent_wrapper.py`), e o `statusLine` configurado na conta não grava os campos de cota. A captura passiva não cobre esse modo hoje.

## Contrato operacional v2

**Fonte:** o cliente oficial Claude Code, executado como `melchior` com a sessão `claude.ai` já autenticada. O produtor em `deploy/bin/claude-plan.py` envia um `control_request` `get_usage` com `skip_behaviors=true`. Não lê nem exporta credenciais e não inicia turno do modelo. A resposta é reduzida no processo; o JSON bruto não é gravado.

**Collector e Adapter:** o produtor emite `v=2`, `sampled_at` em UTC e `windows`, com `5h` derivada de `five_hour` e `weekly` de `seven_day`. Cada janela contém somente `utilization` (0–100) e `resets_at` (UTC ou nulo). `server/claude_adapter.py` valida versão, chaves, tipos, instante e validade; converte para `QuotaReading` do provider `claude:plan`. `server/collectors/quotas.py` grava `used` em centésimos de percentual, `lim=10000` e o `reset_at`. Janela inativa com 0% e sem reset é válida. Uma janela ausente, malformada, expirada ou antiga fica indisponível sem invalidar a outra.

**Cache e frequência:** o produtor roda no retrato do host, com intervalo padrão de 15 minutos (`CLAUDE_PLAN_INTERVAL_MINUTES`, inválido volta a 15). O marker `.claude-plan-attempt` limita tentativas, inclusive quando falham. A gravação é atômica; falha preserva o JSON anterior. O Adapter aceita snapshot de até 20 minutos e rejeita timestamps futuros. O Collector de quotas consome o retrato no ciclo do Cockpit (aproximadamente 4 minutos); portanto a tela pode demorar esse ciclo para refletir nova coleta. Não há frequência externa publicada; 15 minutos é a cadência operacional escolhida para este experimento, não um limite oficial.

**Falhas e operação:** timeout, erro do cliente, envelope diferente, autenticação indisponível ou nenhuma janela utilizável falham sem substituir o retrato anterior. O Collector preserva a última linha válida no banco e informa leitura indisponível; a idade impede que ela seja apresentada como atual. Depois da instalação separada do produtor, a primeira coleta pode ser acionada removendo `/opt/data/z-cockpit/host/.claude-plan-attempt` e iniciando `z-cockpit-host-snapshot.service`; confira `claude-plan.json` (`v: 2`) e `claude:plan` em `/api/infra` ou `/api/agents/overview`. Isso é uma operação no host, não parte do deploy normal da aplicação.

**Divergência de instalação registrada em [z-cockpit#31.08](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.08):** deploy da aplicação instala `/opt/z-cockpit/app`, mas não atualiza os executáveis em `/opt/z-cockpit/bin`. O repositório pode estar em v2 enquanto o produtor do host ainda gera v1; a API só adapta v2. Para alinhar, instalar `deploy/bin/claude-plan.py` e `deploy/bin/host-snapshot.sh` em `/opt/z-cockpit/bin` com o comando registrado abaixo. A validação de 22/12/2026 confirmou a divergência e depois a instalação v2; não presumir que deploys futuros atualizam esse diretório.

## Validação de ponta a ponta

[z-cockpit#31.07](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.07), em 22/12/2026, na mesma conta do servidor. **Verificado**, com o código do repositório e sem gravar no host:

- `/usage`, `deploy/bin/claude-plan.py` e `/usage` de novo, em 4 segundos: 9% na sessão e 5% na semana nas três leituras, com as mesmas renovações (UTC contra America/Sao_Paulo). `/usage` com `num_turns=0` e custo zero.
- A amostra v2 passou por `collect_claude_plan` (banco em memória com o schema) e pela montagem de cotas de `/api/agents/overview` em `server/api_agent_runs.py`: `claude:plan` 5h e semanal disponíveis, com os mesmos percentuais e `reset_at`.
- Renovação independente, fonte indisponível, falha de coleta, recuperação, ausência de prompt e regressão dos outros agentes estão cobertos pela suíte: 2865 testes passaram e 2 foram pulados.

O deploy da aplicação não atualiza `/opt/z-cockpit/bin`. A instalação do produtor é à parte:

```sh
cd /data/git/z-one/z-cockpit
sudo install -m 755 -o root -g root deploy/bin/claude-plan.py deploy/bin/host-snapshot.sh /opt/z-cockpit/bin/
```

Para não esperar o intervalo de 15 minutos, forçar a primeira coleta depois de instalar:

```sh
sudo rm -f /opt/data/z-cockpit/host/.claude-plan-attempt
sudo systemctl start z-cockpit-host-snapshot.service
cat /opt/data/z-cockpit/host/claude-plan.json
```

O coletor `quotas` entra no ciclo de coleta do cockpit; a tela pode levar cerca de 4 minutos para mostrar a leitura.

A instalação está concluída quando `claude-plan.json` tiver `"v": 2` e a tela mostrar as duas janelas disponíveis. Isso substitui a observação de 21/12/2026 sobre script instalado igual ao do repositório.

**Reconferido em 22/12/2026, 18h02 (America/Sao_Paulo):** o coletor do repositório, rodado como `melchior` sem gravar no host, e o `/usage` (zero turnos, custo zero) mostraram 13% na sessão e 5% na semana, com as mesmas renovações. Com ambiente mínimo (`env -i`, só `HOME`, `USER` e `PATH`), o coletor também devolveu v2. O código publicado em `/opt/z-cockpit/app` (`quotas.py` e `api_agent_runs.py`) é igual ao do repositório. Naquele momento o produtor instalado ainda era o antigo, e `claude:plan` seguia `available=false`.

**Instalado no ar em 22/12/2026, 18h21 (America/Sao_Paulo):** `/opt/z-cockpit/bin/claude-plan.py` e `host-snapshot.sh` passaram a ser os do repositório. O retrato `claude-plan.json` saiu com `"v": 2`. Às 18h25, `/usage` (zero turnos, custo zero) e o coletor instalado mostraram 14% na sessão e 5% na semana, com as mesmas renovações: sessão `2026-12-23T01:10:00Z` (22h10 em America/Sao_Paulo) e semana `2026-12-29T04:00:00Z` (1h em America/Sao_Paulo). `/api/infra` e `/api/agents/overview` passaram a trazer `claude:plan` 5h e semanal com `available=true`, os mesmos percentuais e as mesmas renovações.

**Limitação:** `get_usage` é experimental no SDK e pode mudar sem aviso; a paridade foi medida em um único instante.

**Decisões registradas durante [z-cockpit#31.08](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.08):** manter `get_usage` como fonte do retrato v2; conservar 15 minutos como frequência padrão; tratar v1 do host e v2 do repositório como divergência de instalação, não como compatibilidade; instalar `/opt/z-cockpit/bin` à parte; considerar a coleta experimental e mostrar indisponibilidade diante de contrato incompatível. A comprovação disponível é a conta Pro do servidor em 22/12/2026, com consulta textual de custo zero e coleta estruturada coincidentes em momentos observados. Não prova paridade contínua, SLA, frequência segura, nem equivalência com Settings → Usage.
