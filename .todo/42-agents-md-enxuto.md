# 42: AGENTS.md enxuto (proposta, não aplicada)

**Estado (07/12/2026):** proposta para o Hil aprovar. O `AGENTS.md` não foi alterado por esta tarefa.

## Problema

Todo agente lê o `AGENTS.md` inteiro (cerca de 9 KB, perto de 2,5 mil tokens). Boa parte são tabelas que repetem o `.docs/INDEX.md`.

## Proposta

| Seção atual | O que fazer |
| --- | --- |
| Aviso do topo, "Regra única", "Limites de segurança", "Onde fica cada coisa" | Manter sem mudança |
| "Documentação" (três tabelas de docs e a tabela de tarefas) | Trocar por uma linha: "Mapa dos docs: `.docs/INDEX.md` (ou `zk tree --depth 2`). Tarefas: `.todo/README.md`." |
| "Onde documentar" | Trocar por uma linha: "Documente no nó do assunto: `zk find --q <assunto>`." |

Ganho estimado: cerca de 3,5 KB, perto de 40% do arquivo.

## Antes de aplicar

- Há 2 linhas sem commit de outra frente na tabela de docs (`zui.md` e `zui-orbit.md`). Conferir que o `INDEX.md` cobre os dois e avisar quem as escreveu.
- Conferir que `.todo/README.md` indexa as tarefas (hoje não indexa de 16 em diante).
