# Visões — o produto

Um cockpit, não um painel único. Cinco visões sobre a mesma base, cada uma com um público e um momento de uso.

| Visão | Quando você usa | Objetivo |
| --- | --- | --- |
| **Hoje** | diariamente | foco, bloqueios, aprovações e alertas |
| **Portfólio** | semanalmente | saúde dos projetos, estágio, próxima ação |
| **Agentes de IA** | operacional | execuções, falhas, fila, quota, aprovações |
| **Infra & Quotas** | operacional | homelab, backups, certificados, free tiers, deploys |
| **Conhecimento** | quando necessário | ADRs, runbooks, incidentes, prompts |

Cada projeto tem um **micro-dashboard por template** (SaaS, Game, Bot, Infra), nunca um dashboard próprio. Template é **configuração** (quais widgets, quais campos), não código.

## 1. Hoje

A tela mais importante. Layout:

```
[ Foco do dia: 1–3 itens ]
[ Alertas críticos: backup, cert, quota, deploy, agente ]
[ Agentes: rodando | falharam | aguardando aprovação ]
[ Projetos parados há >14 dias ]
[ Próximos marcos da semana ]
[ Ações rápidas: repo | deploy | terminal | rodar agente ]
```

**Regra de ouro:** no máximo **3 projetos ativos**. O resto fica em *parking lot*, com revisão mensal. Sem isso o dashboard vira cemitério de cards.

`is_active` é o campo que sustenta a regra. A UI avisa ao passar de 3, mas não bloqueia — a decisão é do Hil.

### Regras de saúde (RAG calculado)

Dois eixos, porque "saudável e parado" é o estado mais comum e um RAG único o esconde.

| Sinal | Verde | Amarelo | Vermelho |
| --- | --- | --- | --- |
| deploy | último ok | >7 dias sem deploy | último falhou |
| uptime prod | 100% | 1 falha | 3 falhas seguidas |
| backup | <3 dias | 3–7 dias | >7 dias |
| banco de dados | `quick_check` ok, <80% do orçamento | 80–100%, WAL alto, fragmentação | corrompido, sem backup, não abre |
| segredos | obrigatórios presentes, rotação em dia | rotação a 80% do prazo, drift no `.env` | ausente, vencido, `.env` versionado |
| certificado | >14 dias | 7–14 dias | <7 dias |
| quota | <70% | 70–90% | >90% |
| commit | <7 dias | 7–14 dias | >14 dias |
| próxima ação | definida | — | vazia com momentum vermelho |

```
Operação = pior(deploy, uptime, backup, cert, quota, banco, segredo)
Momentum = pior(commit, próxima ação)
RAG      = pior(Operação, Momentum) + motivo (qual eixo puxou)
```

`unknown` é estado válido: coletor que não rodou nas últimas 24h não é "tudo ok". Falha de health só derruba o status após 3 coletas seguidas (histerese).

### Carga cognitiva

`load = ativos + aprovações pendentes + incidentes abertos + ativos sem próxima ação`

Um número só, exibido no topo. Serve para você perceber que assumiu contexto demais.

## 2. Portfólio

Tabela filtrável, uma linha por projeto.

| Campo | Exemplo |
| --- | --- |
| Projeto | `devotio` |
| Categoria | SaaS / Game / Bot / Infra / Devocional / Outro |
| Estágio | Ideia, Protótipo, MVP, Beta, Produção, Manutenção, Arquivado |
| Saúde (RAG) | Verde/Amarelo/Vermelho + motivo curto |
| Próxima ação | "Configurar Stripe sandbox" |
| Próximo marco | "Beta fechado em 15/01" |
| Último commit/deploy | data |
| Repo / Deploy / Runbook | links |
| Quota/custo | % do free tier, custo mensal |
| Bancos | 3 SQLite (2,4GB), 1 corrompido |
| Segredos | dev 8/8, homol 8/8, prod 7/8 (1 vencido) |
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
- saúde do 9router: latência, fallback, rate limit, provedor indisponível

O valor está em **"o que precisa da sua aprovação"**, não em logs. Ação destrutiva nunca é botão direto.

## 4. Infra & Quotas

- Homelab: CPU/RAM/disco, uptime, containers parados (consome o `zlab-dashboard`)
- Bancos: tamanho, crescimento, fragmentação, WAL, integridade e backup por projeto
- Cofre: segredos por projeto e ambiente, rotação vencida, ausentes, cofre trancado
- Backups: idade do último backup por serviço
- Certificados/TLS e DNS
- Free tiers: Cloudflare, Supabase, Convex, Firebase — uso, limite, renovação
- Deploys: último status por projeto
- Terminal web: acessos recentes e falhas de autenticação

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
- quotas de free tier >80%
- bancos corrompidos ou sem backup
- segredos ausentes ou vencidos
- backups >7 dias
- certificados <14 dias
- deploys falhando
- carga cognitiva

Evitar "% de conclusão" como KPI principal. Em projeto com IA e escopo móvel, ela engana.
