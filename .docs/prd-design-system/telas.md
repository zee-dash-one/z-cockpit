---
id: cockpit.design.prd.telas
title: "Design system: telas e prioridade de conteúdo"
summary: "Objetivo e módulos de Hoje, Portfólio, Agentes, Infra & Quotas e Conhecimento, mais a ordem de prioridade de conteúdo decidida em 01/12/2026. Leia ao desenhar ou mudar o que uma tela mostra."
kind: reference
tags: [design, telas, prioridade]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: telas e prioridade de conteúdo

## Contexto

Seção 7 do PRD: o que cada uma das cinco telas deve responder. Só Hoje tem detalhe de seções na spec; as demais têm módulo funcional. A [prioridade de conteúdo](#71-prioridade-de-conteúdo-decidida-pelo-hil-01122026) (decisão do Hil, 01/12/2026) ordena painéis de projetos e agentes. O protótipo que implementa isto está descrito em [protótipo](prototipo.md); a norma atual de interface em [princípios](../principios-ui.md).

## 7. Telas

**VERIFICADO** (spec 3, 4, 5). A tela Hoje é a única com detalhe de seções na spec. As demais têm só módulo funcional. O "o que aparece primeiro" nas outras quatro é PROPOSTA a partir de `design.md` e da spec 5.

## 7.1 Hoje

**Objetivo:** dizer o que merece atenção agora.

**Aparece primeiro:** o núcleo de foco com o projeto selecionado e sua próxima ação. Em seguida, o trilho de ativos e as atenções.

Seções:

| Seção | Papel | Fonte dos dados |
| --- | --- | --- |
| **FocusController** | guarda entidade selecionada e origem. Selecionar não altera a regra dos três, não inicia agentes, não muda prioridade. Na entrada recupera o foco anterior válido; senão escolhe um ativo ou mostra vazio. Atualização não rouba foco. Crítico sinaliza, nunca seleciona sozinho. | estado de interface |
| **ProjectFocus** | núcleo com nome, estágio, saúde operacional, movimento, próxima ação, idade dos dados | `GET /api/today` (`active`), `GET /api/projects` |
| **ActiveProjectRail** | até três ativos, dois estados por item, seleção por clique ou teclado | `GET /api/today` |
| **DailyAttention** | alertas, bloqueios e próximas ações, ordenados por gravidade, prazo e prioridade humana, sem duplicar origem e entidade | alertas: **planejado** (`GET /api/alerts`). Hoje: `warnings` de `/api/today` e projetos ativos sem próxima ação |
| **AgentInbox** | solicitações aguardando decisão, com inspeção antes de aprovar | **planejado** (`GET /api/jobs`, `POST /api/jobs/{id}/approve`). Propostas de tarefa existem: `POST /api/tasks/{id}/approve` |
| **InfraPulse** | rede, backup, bancos, certificados, quotas, com estado e última observação | **planejado** (`GET /api/server/health`) |
| **FocusCapacity** | ativos contra o limite de três, geladeira, revisão mensal | `GET /api/today` (`active`, `parking_lot_count`, `warnings`) |

Notas:

- **VERIFICADO** A API devolve `rag` (red, yellow, green) por projeto. A spec pede dois eixos: saúde operacional e movimento, mais atualidade. `rag` não cobre isso. **PENDÊNCIA:** a API precisa expor saúde e movimento, ou a interface mostra só o que existe e marca o resto como "sem coleta". Não derivar saúde de `rag`.
- **VERIFICADO** `FocusCapacity` mostra "geladeira" na imagem. A API chama `parking_lot`. Ver decisão 2.
- A imagem mostra percentuais ("op 100% | prog 68%"). **DECISÃO** são ilustrativos. Sem métrica real, mostrar travessão ou estado qualitativo.
- O layout do trilho (cartões, lista, estágio) já existe: `GET/PUT /api/settings/today_layout`. **VERIFICADO**

## 7.2 Portfólio

**Objetivo:** ver todos os projetos e editá-los em linha.

**Aparece primeiro:** a lista de projetos, com nome, estágio, ativo, saúde e próxima ação. O projeto selecionado abre no detalhe.

- Edição em linha com validação e conflito (spec 5). A API aceita `next_action`, `next_action_at`, `stage`, `is_active`. **VERIFICADO**
- Selecionar só destaca a linha. Nada é executado (design.md).
- Arquivados ficam fora por padrão: `include_archived=false`. Arquivar não apaga (spec 4). **Arquivar não tem endpoint**: `stage: arquivado` é editável, mas não há rota própria. Tratar como edição de estágio.
- Dados: `GET /api/projects`, `PATCH /api/projects/{slug}`.

## 7.3 Agentes

**Objetivo:** ver o que os agentes fazem, propõem e esperam de aprovação.

**Aparece primeiro:** solicitações aguardando decisão, antes do histórico.

- Seções (spec 5): execuções, propostas, permissões, aprovações, erros, logs e histórico.
- Aprovar exige inspeção, escopo visível, e distingue decisão de execução (critério de aceite).
- **Planejado:** `GET/POST /api/agents`, `POST/DELETE /api/grants`, `GET /api/jobs`. Só o Hil cadastra agentes e concessões.
- Hoje existem apenas propostas de tarefa (`status: proposta`, `proposed_by`) e `POST /api/tasks/{id}/approve`. O restante mostra "sem coleta".
- Nada é executado nesta tela. Os menus são atalhos de leitura (design.md).

## 7.4 Infra & Quotas

**Objetivo:** saber se o homelab está saudável e com quota.

**Aparece primeiro:** estado agregado e os itens que não estão saudáveis, com idade da observação.

- Seções (spec 5): inventário, verificações, backups, certificados, bancos, quotas, evidência temporal.
- Cada coleta tem resultado e origem próprios.
- Falha de coleta preserva o snapshot anterior com idade e motivo.
- Dados: **planejado** (`GET /api/server/health`). Hoje só `GET /api/health`, que descreve o próprio serviço, não o servidor.

## 7.5 Conhecimento

**Objetivo:** consultar decisões, runbooks e incidentes ligados a projetos, serviços e execuções.

**Aparece primeiro:** campo de busca e os itens recentes.

- Consulta e busca. Edição humana quando autorizada (spec 5).
- Dados: **planejado** (`GET /api/projects/{slug}/decisions`, `GET/POST /api/projects/{slug}/docs`, `GET/POST /api/projects/{slug}/changes`). Não há rota de runbooks nem de incidentes na API atual.

---

## 7.1 Prioridade de conteúdo (decidida pelo Hil, 01/12/2026)

Ordem de importância no painel de projetos e agentes. Responde a duas perguntas: "o que faço agora?" e "algum agente precisa de mim?".

| # | Conteúdo | Por quê | Dado disponível |
| --- | --- | --- | --- |
| 1 | Próxima ação por projeto e atenções do dia | núcleo do painel | sim (API) |
| 2 | Aprovações pendentes dos agentes, com inspeção | único ponto em que o Hil age sobre um agente; se ficar escondido, o agente trava sem aviso | não (tarefa 03) |
| 3 | Cota de cada agente: usado, limite, resta, renova | sem isso, o agente para por limite sem aviso prévio | não (coleta de agentes) |
| 4 | Execuções, erros e logs dos agentes | responde o que rodou, o que falhou e por quê | não (coleta de agentes) |
| 5 | Idade dos dados em cada painel ("há 3 min" ou "sem coleta") | impede confiar em verde antigo | parcial (idade da API) |
| 6 | Limite de três ativos e geladeira, com escolha explícita | mantém o foco | sim (API); escolha na tela pendente |

**Pode esperar:** detalhe de bancos e tarefas dentro do Portfólio, bloco de Conhecimento, infraestrutura além do host, e cofre (fase 2).

**Faltam no protótipo e entram quando possível:**
- filtro ou busca no Portfólio, quando a lista crescer;
- data da próxima revisão de cada projeto (já existe na API), para não esquecer um projeto parado.

**Ordem de implementação:** 1 e 6 primeiro (dados já existem). Depois 2 e 4, quando a fila de aprovações e a coleta de agentes existirem. 3 junto com a coleta de cota. 5 em todos os painéis, desde o início.
