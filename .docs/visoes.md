---
id: cockpit.visoes
title: "Visões: o produto"
summary: "As cinco visões do cockpit (Hoje, Portfólio, Agentes, Infra e Quotas, Conhecimento), regras de saúde RAG e KPIs. Leia ao mexer em telas, sinais de saúde ou no que cada visão mostra."
kind: reference
tags: [visoes, produto, rag, kpis, ui]
parent: cockpit
status: stable
updated: 2026-12-07
---

# Visões — o produto

## Contexto

Um cockpit, não um painel único. Cinco visões sobre a mesma base, cada uma com um público e um momento de uso.

**TL;DR:** [Hoje](#1-hoje) é a tela principal (máx. 3 projetos ativos); [regras de saúde](#regras-de-saúde-rag-calculado) usam faixas do usuário; [Portfólio](#2-portfólio), [Agentes](#3-agentes-de-ia), [Infra](#4-infra--quotas), [Conhecimento](#5-conhecimento--decisões) e [KPIs](#kpis-máximo-estes) vêm a seguir.

## As cinco visões

| Visão | Quando você usa | Objetivo |
| --- | --- | --- |
| **Hoje** | diariamente | foco, bloqueios, aprovações e alertas |
| **Portfólio** | semanalmente | saúde dos projetos, estágio, próxima ação |
| **Agentes de IA** | operacional | execuções, falhas, fila, quota, aprovações |
| **Infra & Quotas** | operacional | homelab, backups, certificados, free tiers, deploys |
| **Conhecimento** | quando necessário | ADRs, runbooks, incidentes, prompts |

Cada projeto tem um **micro-dashboard por template** (SaaS, Game, Bot, Infra), nunca um dashboard próprio. Template é **configuração** (quais widgets, quais campos), não código.

## 1. Hoje

A tela mais importante. Layout em duas faixas:

```
[ Hoje ]
[ Herói: círculo do projeto em foco (captura de fundo, estágio, operação,
  movimento, idade) com a próxima ação | menu dos 3 projetos ativos com detalhes ]
[ Atenções e prioridades (alertas, bloqueios, prazos) | Agentes e contagens de projetos ]
```

O herói tem um espaço reservado para a imagem de fundo de destaque. Sem captura, o círculo usa identidade tipográfica neutra — nunca uma imagem inventada. Selecionar um projeto no menu troca o foco, sem ativar, executar ou mudar prioridade.

Aprovações, projetos parados e ações rápidas entram pela lista de atenções e pelo painel de agentes; não são um bloco novo da tela.

Ações rápidas que executam algo (deploy, rodar agente, backup) **não executam**: criam um `job` a partir de um **modelo fixo definido no servidor**. A UI envia só o id do modelo, nunca conteúdo, e o job entra na fila de aprovação como qualquer outro.

**Regra de ouro:** no máximo **3 projetos ativos**. O resto fica em *parking lot*, com revisão mensal. Sem isso o dashboard vira cemitério de cards.

`is_active` é o campo que sustenta a regra. A UI avisa ao passar de 3, mas não bloqueia — a decisão é do Hil.

### Regras de saúde (RAG calculado)

Dois eixos, porque "saudável e parado" é o estado mais comum e um RAG único o esconde.

**As faixas abaixo são padrões de fábrica, não regras fixas.** Quem define o que é aviso (amarelo) e perigo (vermelho) é o usuário: a régua é única, fica no servidor (`ui_settings`, chave `signal_thresholds`, só o que difere do padrão), é editada em `/cockpit/config/` ou por `PUT /api/settings/thresholds` (só o dono humano) e vale igualmente para o RAG dos projetos e para a tela Infra. Cada sinal pode ser desligado: sai do RAG e aparece como "desligado" no motivo. O motivo de cada sinal diz a faixa usada (ex.: "92% do limite (perigo acima de 90%)").

Bordas exatas: nos sinais crescentes (cota, disco, commit, backup, banco, rotação), valor menor que o aviso é verde, do aviso ao perigo (inclusive) é amarelo e acima do perigo é vermelho. No certificado (invertido), mais dias que o aviso é verde, do perigo ao aviso (inclusive) é amarelo e menos que o perigo é vermelho. No uptime, falhas seguidas iguais ou acima do aviso são amarelo e iguais ou acima do perigo, vermelho. No deploy, mais dias que o limite é amarelo (o vermelho continua sendo "último deploy falhou").

| Sinal | Verde | Amarelo | Vermelho |
| --- | --- | --- | --- |
| deploy | último ok | >7 dias sem deploy | último falhou |
| uptime prod | 100% | 1 falha | 3 falhas seguidas |
| backup | <3 dias | 3–7 dias | >7 dias |
| banco de dados | `quick_check` ok, <80% do orçamento | 80–100%, WAL alto, fragmentação | corrompido, sem backup, não abre |
| segredos (fase 2) | obrigatórios presentes, rotação em dia | rotação a 80% do prazo, cofre trancado | ausente, rotação vencida |
| certificado | >14 dias | 7–14 dias | <7 dias |
| quota (cota de agente) | <70% | 70–90% | >90% (a tela Infra usa a mesma régua) |
| disco do servidor (`disk`) | <80% de uso | 80–90% | >90% (sinal do servidor, usado pelos alertas; não entra na conta de cada projeto) |
| rede (sonda) | responde, <300 ms | 1 falha seguida, ou latência 300–2500 ms | 3 falhas seguidas, ou >2500 ms |
| commit | <7 dias | 7–14 dias | >14 dias |
| próxima ação | definida | vazia, projeto no parking lot | vazia, projeto ativo (`is_active=1`) |

```
Operação = pior(deploy, uptime, backup, cert, quota, banco, segredo)
Momentum = pior(commit, próxima ação)
RAG      = pior(Operação, Momentum) + motivo (qual eixo puxou)
```

O sinal "segredos" só entra no cálculo quando o cofre (fase 2) existir; até lá, fica fora da Operação. Drift de `.env` é **não monitorado** e fica fora do MVP.

Rede (`infra.network`: Tailscale e sondas do dono) é um sinal do **servidor**, sem projeto: não entra na Operação de cada projeto. Vai para o Hoje (`network_alerts`, aviso) e para `server_health`, e só quando vermelho com dado fresco; rede sem dado, desatualizada ou sem alvos é `unknown`/`na`, nunca verde (ver [infra-rede.md](infra-rede.md)). Cota é um sinal do servidor (agentes), não de um projeto: entra na Operação dos projetos ativos. O backup de um projeto é o do serviço com o nome do projeto; sem backup com esse nome, o sinal não se aplica. Só o uptime tem histerese (3 falhas seguidas, contadas pela ordem de coleta).

`unknown` é estado válido: coletor que não rodou nas últimas 24h não é "tudo ok". Falha de health só derruba o status após 3 coletas seguidas (histerese).

### Carga cognitiva

`load = ativos + aprovações pendentes + incidentes abertos + ativos sem próxima ação`

Um número só, exibido no topo. Serve para você perceber que assumiu contexto demais.

## 2. Portfólio

**Layout:** detalhe do projeto escolhido à esquerda (nome, remote, caminho, tamanho, saúde, próxima ação); bancos e tarefas à direita; abaixo, a lista de todos os projetos com resumo e um menu de ações por linha.

Tabela filtrável, uma linha por projeto.

| Campo | Exemplo |
| --- | --- |
| Projeto | `devotio` |
| Categoria | SaaS / Game / Bot / Infra / Devocional / Outro |
| Estágio | Ideia, Protótipo, MVP, Beta, Produção, Manutenção, Arquivado |
| Saúde (RAG) | Verde/Amarelo/Vermelho + motivo curto |
| Próxima ação | "Configurar Stripe sandbox" |
| Próximo marco | "Beta fechado em 15/01" (tabela `milestones`) |
| Último commit/deploy | data |
| Repo / Deploy / Runbook | links |
| Quota | % da quota de agentes; free tier: "não monitorado" no MVP |
| Bancos | 3 SQLite (2,4GB), 1 corrompido |
| Segredos (fase 2) | dev 8/8, homol 8/8, prod 7/8 (1 vencido) |
| Risco atual | "Supabase perto do limite" |
| Revisão | data da próxima revisão |

**Próxima ação é o campo que sustenta o cockpit.** Se atualizar levar mais de 10 segundos, em duas semanas a tabela mente. Por isso ele tem dois caminhos baratos: edição inline na tabela e o comando `proj next <slug> "..."` no terminal.

## 3. Agentes de IA

Cada execução vira uma linha em `agent_runs`:

- projeto, tarefa, agente (Claude / Codex / Gemini / OpenCode / Antigravity), modelo
- status: fila, rodando, sucesso, falha, aguardando aprovação
- duração, tokens, consumo de quota, rate limit
- artefato gerado (PR, arquivo, imagem, áudio)
- erro resumido
- aprovação humana (quem, quando)

KPIs:

- taxa de sucesso por agente/modelo
- tempo médio até correção
- fila de aprovações
- falhas por projeto
- saúde do 9router: **não monitorado** (sem coletor; fora do MVP)

O valor está em **"o que precisa da sua aprovação"**, não em logs. Ação destrutiva nunca é botão direto. Só o `melchior` aprova; MALICE e SIX veem o painel em modo leitura (ver [seguranca.md](seguranca.md)).

**Layout:** um cartão por agente, em lista ou em grade. À esquerda, imagem, nome, apelido e o `/usage` (usado, limite, resta, renova, mensalidade). No canto direito, os três números principais (estado, pendências, falhas) e quatro menus resumidos: execuções, aprovações pendentes, erros e logs, histórico.

## 4. Infra & Quotas

- Homelab: CPU/RAM/disco, uptime, containers parados (consome o `zlab-dashboard`)
- Bancos: tamanho, crescimento, fragmentação, WAL, integridade e backup por projeto
- Cofre (fase 2): segredos por projeto e ambiente, rotação vencida, ausentes, cofre trancado
- Backups: idade do último backup por serviço
- Certificados/TLS
- Deploys: último status por projeto

Sem coletor, exibidos como **"não monitorado"** e fora do MVP: DNS, free tiers (Cloudflare, Supabase, Convex, Firebase), terminal web (acessos e falhas de autenticação), 9router e drift de `.env`.

Não construir do zero o que já existe. `zlab-dashboard` cobre o básico do host; Uptime Kuma entra só se for preciso histórico e alerta externo. Prometheus/Grafana é overkill para uma caixa e um usuário.

## 5. Conhecimento / Decisões

- ADR como markdown em `docs/adr/NNN-titulo.md` dentro de cada projeto, indexado pelo coletor
- Runbooks e `.docs/` existentes, indexados (sem editor)
- Incidentes e decisões como `events`

Não construir wiki. O índice lê o que já está versionado.

## KPIs (máximo estes)

- projetos ativos vs. parking lot
- projetos sem atividade há >14 dias
- próxima ação definida? (sim/não)
- saúde RAG por projeto
- agentes: sucesso / falha / fila de aprovação
- quotas de agentes >80% (free tier: não monitorado no MVP)
- bancos corrompidos ou sem backup
- segredos ausentes ou vencidos (fase 2)
- backups >7 dias
- certificados <14 dias
- deploys falhando
- carga cognitiva

Evitar "% de conclusão" como KPI principal. Em projeto com IA e escopo móvel, ela engana.
