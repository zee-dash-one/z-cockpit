# .docs — z-cockpit

Índice da documentação. Leia na ordem abaixo.

| # | Documento | Para quê |
| --- | --- | --- |
| 1 | [visoes.md](visoes.md) | o produto: 5 visões, layout do Hoje, RAG, KPIs, templates |
| 2 | [arquitetura.md](arquitetura.md) | componentes, fluxo de escrita e aprovação, coletores |
| 3 | [modelo-dados.md](modelo-dados.md) | tabelas, estado derivado, retenção e backup |
| 4 | [api.md](api.md) | endpoints, payloads e erros |
| 5 | [seguranca.md](seguranca.md) | acesso interno, CSRF, token de produtor, allowlist |
| 6 | [bancos.md](bancos.md) | bancos por projeto: o que medir, saúde, abertura segura, inventário |
| 7 | [cofre.md](cofre.md) | cofre de segredos por projeto e ambiente, componente `zvault` |
| 8 | [componentes.md](componentes.md) | modularização, contrato de componente, o que extrair |
| 9 | [plano.md](plano.md) | cronograma, fora de escopo, modos de falha |

## Estado

- 01/12/2026: desenho fechado, schema escrito, código não iniciado.
- Porta `127.0.0.1:9090` verificada livre (9087 e 9089 já em uso).
- 01/12/2026: decisões de revisão aplicadas: MVP = dias 1–8 + publicação; cofre é fase 2; usuário `zcockpit`; snapshot servido pelo nginx; autenticação de pessoas **pendente** ([seguranca.md](seguranca.md)).
