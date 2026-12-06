---
id: cockpit.leia-me
title: ".docs: ordem humana antiga e estado de 01/12/2026"
summary: "Histórico: ordem de leitura humana e estado da primeira semana; o índice oficial é INDEX.md. Leia só para contexto de 01/12/2026."
kind: guide
tags: [historico, cockpit]
parent: cockpit
status: deprecated
updated: 2026-12-06
---

# .docs — z-cockpit

## Contexto

**O índice oficial agora é [INDEX.md](INDEX.md)** (mapa em níveis, com o que ler e quando; ver [conhecimento.md](conhecimento.md)). Para navegar gastando pouco contexto, leia o [guia de consumo](conhecimento/consumo.md). A tabela abaixo é a ordem de leitura antiga, mantida para humanos.

## Ordem humana antiga

| # | Documento | Para quê |
| --- | --- | --- |
| 1 | [visoes.md](visoes.md) | o produto: 5 visões, layout do Hoje, RAG, KPIs, templates |
| 2 | [design.md](design.md) | casca visual: regiões, navegação, cores e regras desta fase |
| 2a | [prd-design-system.md](prd-design-system.md) | PRD do design system: tokens, tipografia, geometria, componentes, telas e prioridade |
| 2b | [glossario.md](glossario.md) | termos oficiais usados nas regras dos agentes e na tela |
| 3 | [arquitetura.md](arquitetura.md) | componentes, fluxo de escrita e aprovação, coletores |
| 4 | [modelo-dados.md](modelo-dados.md) | tabelas, estado derivado, retenção e backup |
| 5 | [api.md](api.md) | endpoints, payloads e erros |
| 6 | [seguranca.md](seguranca.md) | acesso interno, CSRF, token de produtor, allowlist |
| 7 | [bancos.md](bancos.md) | bancos por projeto: o que medir, saúde, abertura segura, inventário |
| 8 | [cofre.md](cofre.md) | cofre de segredos por projeto e ambiente, componente `zvault` |
| 9 | [componentes.md](componentes.md) | modularização, contrato de componente, o que extrair |
| 10 | [plano.md](plano.md) | cronograma, fora de escopo, modos de falha |
| 11 | [cerebro.md](cerebro.md) | cérebro dos agentes: tarefas, concessões, memória de mudanças, PRDs, acesso aos projetos |
| 12 | [agendamento.md](agendamento.md) | agendamento do z-cron e alertas no cockpit |

## Estado

- 01/12/2026: desenho fechado, schema escrito, código não iniciado.
- Porta `127.0.0.1:9090` verificada livre (9087 e 9089 já em uso).
- 01/12/2026: decisões de revisão aplicadas: MVP = dias 1–8 + publicação; cofre é fase 2; usuário `zcockpit`; snapshot servido pelo nginx; autenticação de pessoas **pendente** ([seguranca.md](seguranca.md)).
- 01/12/2026: casca visual nova em `web/shell/index.html` servindo `/cockpit/`: menu de cinco telas e seções coloridas, sem imagens, sem percentual e sem dado inventado ([design.md](design.md)).
