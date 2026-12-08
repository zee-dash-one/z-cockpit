---
id: cockpit.web.conhecimento
title: "App web: tela de Conhecimento (docs em níveis)"
summary: "Tela #/conhecimento: árvore em níveis, busca, leitor, Markdown seguro e gestão dos docs (criar, editar, mover, excluir; só o hil local). Leia ao mexer em kn-ui, kn-edit ou na rota."
kind: reference
tags: [web, app, conhecimento, docs]
parent: cockpit.web
status: stable
updated: 2026-12-07
---

# App web: tela de Conhecimento (docs em níveis)

## Contexto

`#/conhecimento` navega `.docs/` do mesmo jeito que o `zk` (guia em [consumo.md](../conhecimento/consumo.md)): raiz, áreas, nós, uma seção por vez. Ler é livre e não pede login. Criar, editar, mover e excluir só liga com a sessão local do `hil` e grava com um botão Salvar ([gestão dos docs](#gestão-dos-docs); desenho em [gestao.md](../conhecimento/gestao.md)). Contrato da API em [conhecimento.md](../api/conhecimento.md). Abas: Documentos (esta), `incidentes` e `eventos` (inalteradas).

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

- **Lista** (`GET knowledge/tree`, uma chamada com `depth=0` só para o seletor): legível de relance. Linha = título, `draft`/`deprecated`, avisos do validador, quantos filhos e resumo em duas linhas; áreas (nível 1) em destaque. Tipo, tokens, caminho, tags, mover e excluir ficam no `⋯` da linha; ordem, totais e "Como consumir" no `⋯` do topo. `<details>` recolhível: a raiz abre, os pais do nó aberto também, o resto fica como o usuário deixou (`sessionStorage`).
- **Transição** (`lib/kn-nav.js`): trocar de seção ou de documento não recarrega a tela. O texto some, o loader fica no meio e o novo texto aparece; a barra e o menu continuam. Cada passo dura metade de `--z-dur-fast` (zero com menos movimento). A view expõe `leaveForNavigation`, que o `app.js` respeita.
- **De onde partir agora** (`lib/kn-start.js`, `GET tasks?project=`): no topo da lista, o que espera o Hil, o que está em andamento e o próximo. O corpo da tarefa pode trazer `Próximo passo:`, `Vez de: Hil|agente` e `Doc: <id>`; proposta sempre conta como esperando o Hil.
- **Busca** (`GET knowledge/search`): texto; as tags ficam em "⋯ filtrar por tag" (`aria-pressed`), 300 ms de espera, resposta velha nunca sobrescreve a nova.
- **Janela do documento**: camada de tela inteira sobre a lista. Barra fixa (título, Editar, Fechar, `⋯`), seções em menu horizontal (`Tudo` = inteiro) e só o texto rola. Fechar volta à lista com filtro, expansão e rolagem. Sem a sessão do hil, Editar fica desligado.
- **Erros**: leituras com `redirectOn401: false` (401/403 não são esperados e viram mensagem, sem login). 404 do nó mostra "Nó não encontrado" com a árvore ao lado; projeto sem docs mostra o estado vazio com o passo a passo.

## Gestão dos docs

**Quem pode.** `auth/me` entra no `loadDocs`. `docsAccess` (`lib/kn-edit.js`) só libera com `kind: human`, `is_owner`, modo e via `local`. Sem isso (stub, sem sessão, outro humano, agente, ou `auth/me` que não respondeu) os botões ficam desligados com o aviso `mcmds cockpit-senha`. 401/403 tardios (propor, aprovar, validar) desligam o formulário na hora, com o mesmo aviso (`redirectOn401: false` em tudo).

**Na edição.** Menu com os títulos `##` do texto (clique leva à linha). Texto digitado e não enviado não se perde ao usar "voltar" ou links: o editor continua por cima até Fechar (que pergunta); fechar ou recarregar a aba também pergunta.

**Salvar.** Uma confirmação (resumo do que muda); a tela faz o pedido (`POST /changes`) e a aprovação em seguida. O motivo é opcional (padrão "edição pela tela"). Se a aprovação falhar, o pedido fica aberto com "Aprovar e gravar" e "Rejeitar".

**Botões.** No leitor: Editar, Mover ou renomear, Excluir e "Novo filho deste documento"; na árvore: "Novo documento". A raiz (`.docs/INDEX.md`) não tem Mover nem Excluir; doc legado (sem front matter) não abre o editor, porque o servidor não grava legado.

**Editor** (`lib/kn-edit-ui.js`, `openWorkbench`): `<textarea>` monoespaçada, sem biblioteca. O texto vive só em memória (nunca `localStorage`, nem na URL) e o nó do editor é reaproveitado a cada atualização da tela; mudar de nó o descarta.

| Parte | O que faz |
| --- | --- |
| Carga | `GET knowledge/doc/{id}` traz o corpo **sem** front matter: o arquivo é remontado dos campos (`composeFile`) e o `sha256` vira o `base_sha256` |
| Validação ao vivo | 600 ms depois da última tecla, `POST knowledge/validate`; resposta velha é descartada (contador) e editar invalida a resposta aceita. Erros locais (esquema, Contexto, 16 KB, orçamento) nem chegam ao servidor |
| Problemas | nível, código, `arquivo:linha`; o clique move o cursor. Problema `link.*` em outro arquivo ganha "Editar este arquivo nesta mudança" (busca por caminho e junta um `update` à mesma mudança) |
| Medidor | bytes, tokens (`bytes / 3,5`) e orçamento do nível (índice 4 KB, nó 12 KB, arquivo 16 KB); só "ok" ou "crítico", sem faixas inventadas |
| Criação guiada | título, pai (seletor da árvore), id sugerido `<pai>.<slug>`, tipo, tags (sugestões das já usadas), resumo e caminho (`.docs/<pasta-do-pai>/<slug>.md`). Modelo com `status: draft`, `updated` de hoje e Contexto + seções. Mexeu no texto: os campos param de reescrevê-lo ("Refazer o modelo" pergunta antes) |
| Linkar no pai | abre o pai na mesma mudança e acrescenta `- [título](rel): resumo` |
| Prévia | `lib/md.js` (seguro), sem o front matter |
| Guia | as 4 dicas de [escrita.md](../conhecimento/escrita.md) ao lado e o aviso de que agentes não gravam: só sugerem por tarefa `proposta` |

**Mover:** o id fica; o novo caminho é validado; opção de alterar o texto junto (links relativos de dentro do arquivo). O aviso diz que quem linka o caminho antigo precisa mudar na mesma mudança; o erro do servidor aparece na lista e leva ao arquivo. **Excluir:** pede o id digitado; nó com filhos obriga escolher `reparent_children_to` (o seletor tira o próprio nó e os descendentes); nunca a raiz.

**Quando Salvar habilita.** Sem erro local nem do servidor **para este texto** e sem bloqueio (id digitado, destino dos filhos); motivo preenchido precisa ter 3 a 200 caracteres. Nenhuma rota de escrita roda sem a confirmação.

**Estado.** `lib/kn-edit.js` `createTracker` consulta `GET knowledge/changes/{id}` (2 s, 3 s, 5 s, 8 s...; para no estado final ou depois de 8 consultas; "Verificar de novo" recomeça; timers injetáveis). Estados: proposta (falta aprovar), aprovada (aguardando o executor), rejeitada, expirada, gravada, falhou. O executor `z-cockpit-docs-writer` pode não estar instalado: com a mudança `approved` e o job `requested`/`approved` o cartão diz "Aguardando o executor" e aponta `deploy/README.md` (seção do executor). **Só `applied` com `commit` conta como gravada**; `applied` sem commit pede conferência. "Mudanças recentes" (`GET knowledge/changes?project=&limit=20`, carregada ao abrir) mostra estado, commit e `result_code`/`error`; proposta antiga ainda pode ser aprovada ou rejeitada ali.

**Erros** (`mapChangeError`): 409 `conflict.base` recarrega a versão nova e guarda o texto do usuário numa caixa só de leitura (copiar, ou "Usar o meu texto sobre a versão nova" com o hash novo); 409 de regra mostra os problemas; 410, 413 (nunca lê o corpo, que pode ser HTML do proxy), 429 e 422 por campo (o motivo aparece junto do campo) em português. Texto da API é sempre texto.

## Markdown seguro

`lib/md.js` é próprio e só monta nós com `h()`: HTML cru, `<script>` e `onerror` aparecem como texto, imagem vira `[imagem: alt]`, nunca há `innerHTML`. Link passa por `resolveDocLink` (`lib/kn-data.js`): `http(s)` abre com `rel="noopener noreferrer nofollow"`; qualquer outro esquema (`javascript:`, `data:`, `vbscript:`, `file:`), `//host`, caminho absoluto, `..` que saia do projeto e arquivo que não seja `.md` viram texto. Id de nó e `.md` relativo (resolvido contra o arquivo aberto) viram `#/conhecimento/<id>`. Limites: 300 mil caracteres, 6 mil linhas, tabela com até 200 linhas e 12 colunas, 6 níveis de aninhamento.

## Código e testes

| Arquivo | Papel |
| --- | --- |
| `views/conhecimento.js` | carga (`loadDocs`), abas, `docsTab` |
| `lib/kn-data.js` | puro: tokens, ramo, ordem, índice da árvore, tags, links, caminhos da API, `loadDoc` |
| `lib/kn-ui.js` | árvore, busca, leitor, "Como consumir" |
| `lib/md.js` | renderizador de Markdown |
| `lib/kn-edit.js` | puro: corpos das 4 operações, front matter, validação local, slug, id e caminho, acesso, erros, estados, `createTracker` |
| `lib/kn-edit-ui.js` | botões, editor (`openWorkbench`), cartão da mudança, "Mudanças recentes" |

Testes em `test/md.test.js`, `kn-data.test.js`, `kn-ui.test.js`, `kn-edit.test.js`, `kn-edit-ui.test.js`, `conhecimento-view.test.js` e `router.test.js` (ataques e texto hostil incluídos).

## Lacunas da API

- `GET /doc` serve o corpo **sem** o front matter e sem uma versão crua: o editor remonta o arquivo dos campos (id, title, summary, kind, tags, parent, status, updated), então a remontagem pode diferir em espaços e aspas do arquivo real (o `base_sha256` é o do arquivo real). Faltam `raw=1` ou um campo com o texto exato.
- Não há como saber se o executor está instalado; a tela só vê o job parado.
- O formato de `ops` dentro de `GET /changes` não está descrito; a tela supõe `op`, `path`, `bytes` e `tokens`. O validate não devolve os tokens de antes (a tela usa os do `GET /doc` e da árvore).
- Renomear id não tem operação própria (é um `update` com filhos e links na mesma mudança).

- A árvore não traz `parent` por nó (o app deduz pela aninhação).
- Sem filtro de busca por `kind` e `status` na tela (a API aceita; falta decisão de interface).
- A busca é feita no índice de 1 h do coletor: doc novo só aparece depois dele.
