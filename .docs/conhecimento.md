---
id: cockpit.conhecimento
title: Conhecimento em níveis
summary: "Como a documentação ramifica em níveis (L0 a L4) para cada agente carregar só o que precisa: guias de consumo e escrita, esquema, CLI zk, API, gestão e decisões."
kind: index
tags: [conhecimento, docs, agentes, zk, mapa]
parent: cockpit
status: stable
updated: 2026-12-18
---

# Conhecimento em níveis

## Contexto

Pedido do Hil (06/12/2026): documentação que ramifica como um índice que afunila a complexidade, com contexto em cada arquivo e o caminho até cada detalhe, para todo agente filtrar e carregar só o que precisa. Fonte da verdade: os Markdown versionados em `.docs/` de cada repositório; o cockpit indexa e serve (o banco é cache). Rollout: z-cockpit, depois z-vault, depois cubu_bot.

## Os níveis

| Nível | Onde | Orçamento | O que diz |
| --- | --- | --- | --- |
| L0 | `AGENTS.md` | curto | regras e o ponteiro para o L1 |
| L1 | `.docs/INDEX.md` (raiz) | 4 KB | áreas e quando ler cada uma |
| L2 | índice de área (`kind: index`) | 4 KB | filhos e quando ler cada um |
| L3 | nó (`guide`, `reference`, ...) | 12 KB | Contexto e seções |
| L4 | seção (`id#âncora`) | 6 KB (aviso) | um assunto só |

## Filhos

| Nó | Quando ler |
| --- | --- |
| [Consumo](conhecimento/consumo.md) | **todo agente, antes de abrir docs**: navegar gastando pouco contexto |
| [Escrita](conhecimento/escrita.md) | ao criar, editar ou converter um doc |
| [Esquema](conhecimento/esquema.md) | front matter, ids, tags, orçamentos, códigos do `zk validate` |
| [Ferramentas](conhecimento/ferramentas.md) | CLI `zk`, `_index.json`, coletor, rotas de leitura, banco |
| [Graphify](conhecimento/graphify.md) | instalação, geração e consultas do grafo local de código e documentação |
| [Gestão](conhecimento/gestao.md) | criar, alterar, excluir e mover pela tela: pedido, aprovação, executor `docs_write` (fase 2, servidor pronto) |
| [Decisões](conhecimento/decisoes.md) | por que assim e onde o desenho desviou do pedido |
| [Como as cotas sao calculadas](conhecimento/cotas-calculo.md) | fontes, precedencia, percentuais, severidade, janelas, contas, rate limiting, Codex, OpenCode, Grok, 9router, detector, config |
