---
id: cockpit.fonte-unica
title: "Regra: uma única fonte de verdade para cada dado"
summary: "Todo dado do cockpit, principalmente o externo, tem uma só fonte; o resto lê dela. Fontes definidas e cópias a eliminar. Leia antes de criar lista, constante ou tabela nova."
kind: decision
tags: [regra, fonte-unica, agentes, limites, prds, docs, saude]
parent: cockpit
status: stable
updated: 2026-12-09
---

# Regra: uma única fonte de verdade para cada dado

## Contexto

Decisão do Hil em 09/12/2026. Qualquer dado ou informação do cockpit, **principalmente a que vem de fora** (agentes, limites de uso, docs de conhecimento, PRDs, saúde e status do servidor), tem **uma única fonte**. Todo o resto (API, telas, testes, rotinas, prompts) lê dessa fonte; ninguém copia o valor para uma lista, constante ou texto próprio. Leia antes de criar lista fixa, constante, tabela ou tela que mostre um dado que já existe em outro lugar.

## A regra

1. **Um dado, um dono.** Antes de guardar ou mostrar um dado, descubra onde ele já nasce. Se existe, leia dali. Se não existe, crie a fonte uma vez e registre aqui.
2. **O dono é quem mede ou decide**, não quem exibe: o limite de um agente é o que o agente ou o provedor informa; a lista de agentes é o cadastro de executores; o texto de um doc é o arquivo em `.docs/`.
3. **Cópia só como cache descartável**, com a fonte nomeada ao lado e sem poder divergir: se a fonte muda, a cópia muda sozinha ou some.
4. **Nunca inventar valor.** Sem fonte não há número: a tela mostra "sem medição", não zero nem um teto chutado.
5. **Teste cobra a regra:** um teste lê a fonte e confere que nenhuma tela ou rota repete a lista à mão.

## Fontes definidas

| Dado | Fonte única | Quem lê |
| --- | --- | --- |
| Lista de agentes e tipos | cadastro de executores (`server/executors.py`: tipos; tabela `executors`: agentes ligados) | rotas e telas, pelo `GET /api/executors` |
| Limite e uso de cada agente | tabela `quotas` (um coletor por provedor, um limite por provedor) | Quotas, Agentes, ícone de agentes, alertas |
| Faixas de aviso e perigo | `settings/thresholds` (do usuário) | todas as telas |
| Docs de conhecimento dos projetos | arquivos `.docs/` de cada repositório, indexados pelo `zk` | tela Conhecimento, agentes, busca |
| Saúde e status do servidor | coletores gravando no banco do cockpit | Hoje, Infra, alertas |

## Cópias que ainda existem (levantamento de 09/12/2026)

**Verificado no código:** a lista de agentes aparece repetida à mão em `server/jobs_core.py` (`ON_REQUEST_AGENTS`), `web/app/lib/agent-ask.js` (`ASK_AGENTS`), `web/app/lib/agents-view.js` (`ON_REQUEST_AGENTS`), `web/app/lib/executors.js` e `web/app/views/infra.js` (`KNOWN_QUOTA_AGENTS`), além do valor padrão de `agentSlugs`. O limite de contas 9router tem um teto padrão fixo em `server/collectors/ninerouter.py` (`DEFAULT_LIMITS`).

**Pendência, ainda não verificado:** de onde vem o limite da MALICE (a tela de Quotas chegou a mostrar "0 de 2000", valor que ninguém mede); se os PRDs que aparecem na tela PRDs vêm do banco e dos `.docs/` por dois caminhos; e se a saúde do servidor chega à tela por mais de um caminho.

**Como corrigir:** uma fonte por vez, começando pela lista de agentes (a de menor risco e a que mais se repete); cada passo troca a cópia pela leitura da fonte e leva um teste que impede a cópia de voltar.
