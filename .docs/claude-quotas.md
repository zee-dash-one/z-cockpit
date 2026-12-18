---
id: cockpit.claude-quotas
title: "Claude Code: fonte das cotas da assinatura"
summary: "Investigação do Usage da conta Claude Code do servidor: fonte suportada por sessão, limites de atualização e evidência necessária antes de integrar."
kind: reference
tags: [claude, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-18
---

# Claude Code: fonte das cotas da assinatura

## Contexto

A investigação de [z-cockpit#31.02](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.02) procurou ler os mesmos limites da assinatura exibidos no Usage da conta do servidor.
O cliente oficial retornou o Usage em modo não interativo na conta do servidor. O JSON encapsula texto de apresentação. A barra de status oferece campos estruturados durante sessões ativas.
A auditoria de [z-cockpit#31.01](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.01) descreve a [telemetria local em vigor](conhecimento/cotas-calculo.md), calculada com transcritos e tetos operacionais.

## Verificado

Em 18/12/2026, no usuário que produz o retrato local do Claude, `claude --version` retornou 2.1.352. A projeção dos campos `loggedIn`, `authMethod`, `apiProvider` e `subscriptionType` de `claude auth status --json` confirmou sessão ativa via `claude.ai`, provedor `firstParty` e plano Pro. Na repetição, uma sessão interativa na raiz do repositório com `--setting-sources user` voltou a exibir o diálogo de confiança. A sessão foi encerrada sem conceder confiança, executar `/usage` ou enviar mensagem ao modelo. Nenhuma leitura das janelas foi obtida nesse teste.

| Superfície | O que fornece | Limite para o cockpit |
| --- | --- | --- |
| Settings → Usage e `/usage` do Claude Code | Referências oficiais para inspeção humana, com consumo do plano e renovação. | O SDK documenta `/usage` como comando de sessão. Na CLI, o envelope JSON contém o texto do comando no campo `result`. [Resposta do SDK](https://code.claude.com/docs/en/agent-sdk/typescript#sdklocalcommandoutputmessage) [Comandos](https://code.claude.com/docs/en/commands) · [Referência da CLI](https://code.claude.com/docs/en/cli-reference) · [Usage](https://support.claude.com/en/articles/9797557-usage-limit-best-practices) |
| JSON em stdin do `statusLine` | O cliente oficial autenticado entrega `rate_limits.five_hour` e `rate_limits.seven_day`, cada qual com `used_percentage` e `resets_at` em segundos Unix. | Depende da primeira resposta da API na sessão. Cada janela pode faltar e o cliente a remove após o respectivo reset. [Barra de status](https://code.claude.com/docs/en/statusline) |
| Evento `rate_limit_event` do Agent SDK | Evento de limite associado a uma sessão, com utilização e renovação opcionais. | O contrato não garante um par de janelas nem leitura avulsa. O runner atual usa `claude -p`. A documentação da barra de status não estabelece entrega do JSON nesse modo. [Referência do SDK](https://code.claude.com/docs/en/agent-sdk/typescript#sdkratelimitevent) |
| Admin APIs de Analytics | Relatórios de uso e custo de organização, com credencial administrativa própria. | O Claude Code Analytics exclui assinaturas autenticadas em claude.ai. O Usage and Cost Analytics cobre uso e custo da plataforma API. [Claude Code Analytics](https://platform.claude.com/docs/en/manage-claude/claude-code-analytics-api) · [Usage and Cost Analytics](https://platform.claude.com/docs/en/manage-claude/usage-cost-analytics-api) |

### Consulta não interativa na conta do servidor

No Claude Code 2.1.352, uma execução de `/usage` em modo print retornou código 0 e um envelope JSON com `type=result`, `subtype=success` e `is_error=false`. O campo textual `result` continha percentuais, referências a sessão e semana e indicação de renovação. O resultado registrou `num_turns=0`, contadores de tokens zerados e `total_cost_usd=0`. Esses campos medem a execução observada. A Anthropic não publica tarifa ou limite de frequência para leituras automatizadas do comando. [Referência da CLI](https://code.claude.com/docs/en/cli-reference) · [Comandos no SDK](https://code.claude.com/docs/en/agent-sdk/skills)

A chamada de diagnóstico usou a sessão local Pro do cliente oficial e as seguintes opções para isolar a execução:

```sh
timeout 20s claude -p --output-format json --no-session-persistence \
  --setting-sources '' --settings '{"disableAllHooks":true}' \
  --strict-mcp-config --mcp-config '{"mcpServers":{}}' --tools '' \
  --max-turns 1 --max-budget-usd 0.01 /usage
```

O teste processou a resposta em memória e registrou presença de campos e marcadores. O corpo bruto e os valores da conta ficaram fora do registro. A lista de comandos do SDK e o formato do envelope são documentados. A investigação não encontrou um esquema público para as linhas dentro de `result`, nem confirmou sua estabilidade entre versões, idiomas ou tipos de plano.

### Janelas e atualização

No Pro, a janela de sessão começa na primeira mensagem e renova cinco horas depois. A janela semanal de todos os modelos tem dia e hora definidos para a conta. O consumo é compartilhado entre as superfícies do Claude. Para comparar a barra de status com o Usage, use o percentual consumido e o instante de renovação de cada janela, com a mesma conta, observações próximas no tempo e o mesmo fuso. [Janelas e renovação](https://support.claude.com/en/articles/11647753-how-do-usage-and-length-limits-work)

O changelog da Anthropic documenta que janelas de editor e sessões não interativas na mesma máquina podem compartilhar uma leitura do Usage feita no último minuto. Também descreve recuo após limitação ou rejeição da autenticação e exibição dos últimos valores conhecidos com indicação de idade em `/usage`. O minuto descreve o reaproveitamento interno do cliente. A frequência permitida e o custo de uma consulta independente continuam sem contrato público. [Changelog do Claude Code](https://code.claude.com/docs/en/changelog)

A documentação do `statusLine` define as janelas de 5 horas e 7 dias. O changelog também registra barras semanais específicas por modelo em `/usage`. A comparação deve usar a barra semanal de todos os modelos e registrar a idade da leitura quando indicada. A equivalência com o painel inteiro segue sem evidência. [Campos do statusLine](https://code.claude.com/docs/en/statusline) · [Changelog do Claude Code](https://code.claude.com/docs/en/changelog)

## Decisão

Usar a leitura não interativa como evidência diagnóstica. Condicionar seu uso como fonte automática à validação de paridade, atualização e interpretação do texto. Considerar os campos estruturados da barra de status para captura passiva durante uso normal. Ler esse JSON não envia uma mensagem adicional. Iniciar uma inferência só para preencher os campos consumiria a cota do plano e poderia usar créditos, caso habilitados. A documentação descreve eventos da sessão que atualizam a barra e um agrupamento local de 300 ms. Esse intervalo não estabelece frequência de consulta à Anthropic, SLA de atualização ou disponibilidade quando o cliente está ocioso. [Atualizações da barra](https://code.claude.com/docs/en/statusline) · [Créditos de uso](https://support.claude.com/en/articles/12429409-manage-usage-credits-for-paid-claude-plans)

A rota OAuth de Usage citada em relatos públicos fica fora do contrato de integração. A documentação pública consultada não especifica estabilidade do esquema, custo da consulta ou limite de chamadas para um coletor externo. Os relatos de HTTP 429 não definem um orçamento de polling. A autenticação permanece no cliente oficial. [Política de autenticação](https://code.claude.com/docs/en/legal-and-compliance#authentication-and-credential-use) · [Relato de HTTP 429](https://github.com/anthropics/claude-code/issues/31021)

Em uma integração futura, extrair somente percentual, renovação por janela e instante da observação. Descartar o restante do JSON da barra, que também pode carregar identificadores de sessão, diretórios e caminhos de transcritos. Manter credenciais, cookies e corpo bruto fora do cockpit. Tratar os horários como instantes UTC e converter para o fuso de exibição. Preservar a última leitura válida de cada janela em falha, com indicação de idade, e retirar sua validade atual ao passar o reset. Por exemplo, se o cliente entregar só a janela semanal, a sessão continua desatualizada ou sem medição, conforme o histórico disponível.

## Pendência

Comparar, na mesma conta e em horários próximos, os percentuais e as renovações de sessão e da semana de todos os modelos retornados pelo comando com Settings → Usage. Confirmar a interpretação da idade do dado, fuso, barras por modelo e falhas parciais antes de automatizar. Para a captura passiva, confirmar a entrega nos modos usados pelo runner. A frequência e a atualização sob demanda continuam sem garantia publicada. Sem leitura oficial válida, mostrar indisponibilidade para a cota da assinatura e manter tokens e requisições locais identificados como telemetria.
