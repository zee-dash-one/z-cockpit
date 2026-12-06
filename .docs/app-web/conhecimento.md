---
id: cockpit.web.conhecimento
title: "App web: tela de Conhecimento (docs em níveis)"
summary: "Tela #/conhecimento: árvore em níveis com tokens, busca por texto e tag, leitor de nó por seção, Markdown seguro e deep link. Só leitura. Leia ao mexer em kn-ui, kn-data, md ou na rota."
kind: reference
tags: [web, app, conhecimento, docs]
parent: cockpit.web
status: stable
updated: 2026-12-06
---

# App web: tela de Conhecimento (docs em níveis)

## Contexto

`#/conhecimento` navega `.docs/` do mesmo jeito que o `zk` (guia em [consumo.md](../conhecimento/consumo.md)): raiz, áreas, nós, uma seção por vez. Só leitura, sem login; a gestão (criar, alterar, excluir) é outra etapa e depende do servidor ([gestao.md](../conhecimento/gestao.md)). Contrato da API em [conhecimento.md](../api/conhecimento.md). Abas: Documentos (esta), `incidentes` e `eventos` (inalteradas).

## Rotas e deep link

| Hash | Mostra |
| --- | --- |
| `#/conhecimento` | árvore do projeto (padrão `z-cockpit`), busca e "Como consumir" |
| `#/conhecimento/<id>` | o nó: bloco Contexto (ou o primeiro de nível 2 se não houver) |
| `#/conhecimento/<id>?secao=<âncora>` | só essa seção (`?section=` da API) |
| `#/conhecimento/<id>?inteiro=1` | documento inteiro (o botão mostra os tokens antes) |
| `#/conhecimento?caminho=.docs/api.md` | doc legado ou fora da árvore, por caminho |
| `...?projeto=<slug>` | outro projeto (o seletor usa isto) |

`lib/router.js` valida tudo e descarta o inválido: id fora de `^[a-z0-9]+([.-][a-z0-9]+)*$` (80), seção fora de letras, dígitos, `_` e `-`, caminho absoluto, com `..`, `//` ou que não termine em `.md`. Vai em `route.params` (`projeto`, `secao`, `caminho`, `inteiro`); só esta tela tem `params`.

## O que a tela faz

- **Árvore** (`GET knowledge/tree`, uma chamada com `depth=0` só para o seletor): `<details>` recolhível; a raiz abre, os pais do nó aberto também, o resto fica como o usuário deixou (`sessionStorage`). Cada linha: ícone e palavra do `kind`, título, `draft`/`deprecated` visíveis (estável não aparece), avisos do validador e **tokens do nó mais o ramo** (nó e descendentes). Ordem do pai ou "mais pesado primeiro". Órfãos e legados em grupos próprios.
- **Busca** (`GET knowledge/search`): texto e tags clicáveis (`aria-pressed`), 300 ms de espera, resposta velha nunca sobrescreve a nova. Resultado com summary, tokens e seções que casaram; o clique abre o nó.
- **Leitor**: migalhas pelos pais, metadados, mapa de seções com tokens, só a seção escolhida (`loadDoc`: primeiro `toc=1`, depois `section=`), filhos com summary. Botão "Editar" desabilitado ("em breve: exige sessão local do hil"), sem nada que escreva.
- **Erros**: leituras com `redirectOn401: false` (401/403 não são esperados e viram mensagem, sem login). 404 do nó mostra "Nó não encontrado" com a árvore ao lado; projeto sem docs mostra o estado vazio com o passo a passo.

## Markdown seguro

`lib/md.js` é próprio e só monta nós com `h()`: HTML cru, `<script>` e `onerror` aparecem como texto, imagem vira `[imagem: alt]`, nunca há `innerHTML`. Link passa por `resolveDocLink` (`lib/kn-data.js`): `http(s)` abre com `rel="noopener noreferrer nofollow"`; qualquer outro esquema (`javascript:`, `data:`, `vbscript:`, `file:`), `//host`, caminho absoluto, `..` que saia do projeto e arquivo que não seja `.md` viram texto. Id de nó e `.md` relativo (resolvido contra o arquivo aberto) viram `#/conhecimento/<id>`. Limites: 300 mil caracteres, 6 mil linhas, tabela com até 200 linhas e 12 colunas, 6 níveis de aninhamento.

## Código e testes

| Arquivo | Papel |
| --- | --- |
| `views/conhecimento.js` | carga (`loadDocs`), abas, `docsTab` |
| `lib/kn-data.js` | puro: tokens, ramo, ordem, índice da árvore, tags, links, caminhos da API, `loadDoc` |
| `lib/kn-ui.js` | árvore, busca, leitor, "Como consumir" |
| `lib/md.js` | renderizador de Markdown |

Testes em `test/md.test.js`, `kn-data.test.js`, `kn-ui.test.js`, `conhecimento-view.test.js` e `router.test.js` (ataques incluídos).

## Lacunas da API

- A árvore não traz `parent` por nó (o app deduz pela aninhação).
- Sem filtro de busca por `kind` e `status` na tela (a API aceita; falta decisão de interface).
- A busca é feita no índice de 1 h do coletor: doc novo só aparece depois dele.
