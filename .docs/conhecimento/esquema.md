---
id: cockpit.conhecimento.esquema
title: "Esquema: níveis, front matter, orçamentos e validação"
summary: "Regras formais do zk: o que cada nível contém, os campos do front matter e o formato aceito, estrutura do corpo, orçamentos de tamanho e os códigos de erro e aviso."
kind: reference
tags: [conhecimento, zk, esquema, validacao]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-06
---

# Esquema: níveis, front matter, orçamentos e validação

## Contexto

Referência exata do que o `zk validate` confere. Para o porquê, veja [decisoes.md](decisoes.md); para escrever bem, [escrita.md](escrita.md). A árvore vem do campo `parent` (por id), não das pastas: a pasta é só convenção para agrupar filhos.

## Níveis

| Nível | Arquivo | `kind` | Regra |
| --- | --- | --- | --- |
| L0 | `AGENTS.md` | (sem front matter) | regras do repositório e um ponteiro para `.docs/INDEX.md` e o guia de consumo |
| L1 | `.docs/INDEX.md` | `index` | a raiz: sem `parent`; o `id` dela é o espaço de nomes (`cockpit`) de todos os ids do repositório |
| L2 | índice de área | `index` | linka cada filho com "quando ler"; caminho livre (`cofre.md` ou `cofre/INDEX.md`) |
| L3 | nó | `guide`, `reference`, `decision`, `runbook`, `plan` | `## Contexto` primeiro, depois seções de um assunto cada |
| L4 | seção | (âncora) | `## ` ou `### `; lida com `zk show id#âncora` |

Ficam fora da árvore: arquivos e pastas começados por `.` ou `_` (rascunho, `_index.json`), pastas além de 4 níveis abaixo de `.docs/` (ou da raiz extra) e mais de 500 arquivos no total.

## Raízes extras

Um repositório com docs fora de `.docs/` (o cubu_bot tem `docs/`, com links de código para lá) declara a pasta em `.docs/zk.json`, em vez de movê-la:

```json
{"extra_roots": ["docs"]}
```

Os `.md` da raiz extra entram no mesmo corpus (mesmo espaço de nomes, `parent`, links e orçamentos; o legado continua só aviso) e no `_index.json`, que ganha a chave `extra_roots` (sem ela, o índice fica igual byte a byte). Regras, com falha fechada (`config.invalid` e **nenhuma** raiz extra lida): arquivo comum sem symlink, até 4 KB, JSON UTF-8 sem BOM, só a chave `extra_roots` (sem repetir chave, sem `NaN`), de 1 a 4 nomes sem repetir; cada um é um nome de pasta da raiz do repositório (sem `/`, `..`, nem começar por `.` ou `_`; nunca `.docs` ou `.git`), pasta comum (não symlink) que continua dentro do repositório. Dentro dela valem as mesmas defesas da caminhada (symlink, profundidade, nomes) e o limite de 500 arquivos é o total. **Somente leitura para o cockpit:** a gestão só grava em `.docs/` (ver [gestao.md](gestao.md#executor)).

## Front matter

Primeira linha `---`, última `---`, até 24 linhas e 2 KB. Só estas chaves:

| Campo | Obrigatório | Regra | Exemplo |
| --- | --- | --- | --- |
| `id` | sim | `^[a-z0-9]+([.-][a-z0-9]+)*$`, até 80; único; começa com o id da raiz e `.` | `cockpit.cofre.integracao` |
| `title` | sim | até 120 caracteres | `"Cofre: integração implementada"` |
| `summary` | sim | até 200: o que é e quando ler | `"O que está no ar... Leia antes de..."` |
| `kind` | sim | `index`, `guide`, `reference`, `decision`, `runbook`, `plan` | `reference` |
| `tags` | não | lista `[a, b]`, até 8, `^[a-z0-9][a-z0-9-]{0,31}$`, sem repetir | `[cofre, reveal]` |
| `parent` | sim, exceto na raiz | um id existente (nunca caminho) | `cockpit.cofre` |
| `status` | sim | `draft`, `stable`, `deprecated` | `stable` |
| `updated` | sim | data válida `AAAA-MM-DD` | `2026-12-06` |

## Formato aceito

O parser é próprio e mínimo (nunca um carregador YAML genérico). Aceita só `chave: valor` numa linha e listas no formato `[a, b]`. Valor com `: `, ` #` ou tab, ou que comece com `& * ! | > % @ { } [ ] ' " # , ? : - < = ~` ou crase, precisa de aspas (duplas ou simples, sem escape e sem a mesma aspa dentro). Recusa: âncora e alias (`&a`, `*a`), tags (`!!python/...`), blocos (`|`, `>`), mapas aninhados, listas em várias linhas, `%YAML`, chave fora da lista, chave repetida, caractere de controle e BOM. Tudo é texto: `2026-12-06` não vira data.

## Corpo

- `# Título` (aviso se faltar) e o primeiro `## ` é `## Contexto` (erro se não for), com até 1200 bytes (aviso).
- Âncoras no padrão do GitHub: minúsculas, acentos mantidos, pontuação removida, espaço vira `-`, repetidas ganham `-1`, `-2`. "Implementação da fase 2 (05/12/2026)" vira `implementação-da-fase-2-05122026`. Títulos dentro de bloco de código não contam.
- Links relativos ao arquivo; absoluto (`/x`) e saída do repositório (`../../..`) são erro; arquivo ou âncora inexistentes são erro. Links dentro de código são ignorados; `http(s):` não é conferido.
- Índice com filho sem link no corpo: aviso.

## Orçamentos

| O quê | Limite | Acima disso |
| --- | --- | --- |
| nó `index` (L1, L2) | 4 KB | erro: dividir em áreas |
| demais nós (L3) | 12 KB | erro: dividir em filhos |
| seção `## ` | 6 KB | aviso: separar assuntos |
| `## Contexto` | 1200 bytes | aviso: encurtar |
| arquivo lido | 256 KB | erro `file.too_big`: nem é lido |

Tokens são estimados por `bytes / 3,5` (conservador para português). Em doc legado, orçamento e links são só aviso.

## Códigos

| Código | Nível | Quando |
| --- | --- | --- |
| `fm.syntax`, `fm.too_big`, `fm.unknown_key`, `fm.duplicate_key`, `fm.field` | erro | front matter fora da regra |
| `fm.missing` | aviso | doc legado sem front matter (`--strict` reprova) |
| `id.duplicate`, `id.namespace` | erro | id repetido (o primeiro por caminho fica) ou fora da raiz |
| `parent.missing`, `parent.cycle` | erro | pai inexistente, legado ou ciclo |
| `root.missing`, `root.parent`, `root.kind` | erro | raiz ausente ou errada |
| `doc.context` / `doc.h1` | erro / aviso | Contexto ausente / título ausente |
| `budget.doc` | erro (aviso no legado) | acima do orçamento |
| `budget.section`, `budget.context`, `index.unlinked_child` | aviso | ver acima |
| `link.outside`, `link.broken`, `link.anchor` | erro (aviso no legado) | link inválido |
| `file.too_big`, `file.encoding`, `file.symlink_outside` | erro | arquivo recusado |
| `config.invalid` | erro | `.docs/zk.json` fora da regra: nenhuma raiz extra é lida |
| `file.name`, `walk.depth`, `walk.symlink_dir` | aviso | ignorado na caminhada |
| `walk.limit` | erro | mais de 500 arquivos |
| `index.stale` | erro | `_index.json` ausente ou desatualizado (`--no-index` pula) |
