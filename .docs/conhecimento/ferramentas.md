---
id: cockpit.conhecimento.ferramentas
title: "Ferramentas: CLI zk, índice, coletor, rotas e banco"
summary: "Onde vive o código do zk, os comandos e códigos de saída da CLI, o formato do _index.json, o que o coletor knowledge grava, as rotas de leitura e as tabelas."
kind: reference
tags: [conhecimento, zk, cli, api, coletor]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-07
---

# Ferramentas: CLI zk, índice, coletor, rotas e banco

## Contexto

As peças que leem a organização descrita em [esquema.md](esquema.md). Uma biblioteca só (`zk/`), usada pela CLI offline e pelo coletor do cockpit, garante que a regra é a mesma nos dois lados. Como usar no dia a dia: [consumo.md](consumo.md).

## Onde vive o código

`zk/` na raiz do z-cockpit (`core.py`: front matter, seções, caminhada, validação, índice, busca; `cli.py`: comandos). Só biblioteca padrão, sem rede e sem importar nada de `server/`. A API e o coletor importam `zk`: a cópia do código para `/opt/z-cockpit/app` (hoje manual, por pasta) **precisa incluir `zk/`** (ver `deploy/README.md`). Outros repositórios usam por caminho, sem copiar nada:

```sh
python3 /data/git/z-one/z-cockpit/zk --root /data/git/z-one/z-vault validate
PYTHONPATH=/data/git/z-one/z-cockpit python3 -m zk tree
```

Quando z-vault e cubu_bot adotarem, o pacote pode virar repositório próprio (`z-knowledge`), com o cockpit fixando a versão. Testes: `tests/blue/test_zk_blue.py`, `tests/red/test_zk_attack.py`, `tests/blue/test_zk_find_blue.py` e `tests/red/test_zk_find_attack.py` (busca).

## CLI

| Comando | Faz | Saída |
| --- | --- | --- |
| `build [--check]` | grava `.docs/_index.json` (atômico; recusa destino symlink); `--check` só compara | 1 se houver erro de validação, se `--check` achar diferença ou se não puder gravar |
| `validate [--strict] [--json] [--no-index]` | todas as regras do esquema e o índice em dia | 1 com erro (com `--strict`, também com aviso) |
| `tree [--from ID] [--depth N] [--summary] [--legacy]` | árvore com kind, status (se não `stable`) e tokens | 1 sem raiz |
| `find [--tag T]... [--q TERMOS] [--kind K] [--status S] [--limit N] [--legacy] [--json]` | busca em **termos** (palavras de 2+ letras, sem acento e sem maiúscula; todos precisam aparecer no nó, senão repete com qualquer um e avisa `correspondência parcial`) em título, id, tags, summary, títulos de seção **e corpo**, com peso (título e tags > summary e títulos > corpo). Mostra até 8 nós (`--limit`, teto 50) e, por nó, até 3 seções com `id#âncora`, tokens e um trecho de até 100 caracteres. Consulta de até 12 termos e 200 caracteres. `--sections` é aceito, mas não faz mais falta | 1 sem resultado (a mensagem sugere `zk tree --depth 2`) |
| `show REF [--section A] [--toc] [--meta]` | nó inteiro (sem o front matter), uma seção, o mapa ou os metadados; `REF` = id, `id#âncora`, `.docs/x.md` ou `x.md` | 1 se não achar (a mensagem lista os 3 ids mais parecidos) |

Com `.docs/zk.json` ([raízes extras](esquema.md#raízes-extras)), todos os comandos enxergam também os `.md` da raiz extra (`show docs/x.md` por caminho). `--root` vale antes ou depois do comando; sem ele, a raiz é a primeira pasta acima com `.docs/`. Sem `.docs/`: saída 2. `show` só consulta o que a caminhada leu: nunca abre um caminho vindo do argumento.

`find` lê só o texto que a caminhada já carregou (não abre arquivo, não segue symlink), tira caracteres de controle da consulta e da saída e nunca executa nada do conteúdo. `--json` mantém os campos de sempre e acrescenta `score` (nó e seção) e `snippet` (seção); sem `--limit`, o JSON traz todos os nós. Ranking: soma dos pesos por termo; empate vai para o nó com menos tokens. Dentro do nó, a seção com a frase inteira ou com mais termos vem primeiro. Sem `--limit`, a saída de texto é aparada para caber em ~1,5 mil caracteres (nós além do primeiro perdem seções).

## O índice `_index.json`

Gerado do front matter dos nós válidos (docs legados ficam fora), determinístico (sem data), JSON válido com **um campo por linha** (indentação de 1 espaço por nível) e linhas curtas, para o `grep -r` imprimir só a linha que casou e não despejar nós inteiros (medido em 06/12/2026: a maior linha tinha 13.140 caracteres). Listas curtas (`tags`, `children`) ficam numa linha; lista que passa de ~200 caracteres vira um item por linha; cada seção do nó ocupa uma linha própria (`{"anchor": ..., "title": ..., "level": 2, "tokens": N, "summary": ...}`), que só se abre em campos se não couber. Mesmas chaves, valores e ordem de antes; só duas coisas são cortadas, de forma determinística: **título de seção com mais de 80 caracteres** vira os 79 primeiros + `…` (âncora acima de 120, que o `zk show` já recusa, idem), e qualquer texto que passe de 214 caracteres já escapados (o `summary` de 200 cabe inteiro) é cortado com `…`. Teto: nenhuma linha passa de ~240 caracteres.

```json
{
 "format": "zk-index/1",
 "generator": "zk 0.1.0",
 "root": "cockpit",
 "count": 18,
 "tags": {
  "cofre": ["cockpit.cofre", ...]
 },
 "docs": [
  {
   "id": "cockpit.cofre",
   "title": "...",
   "tags": ["cofre", "mapa"],
   "children": ["cockpit.cofre.integracao", "cockpit.cofre.desenho"],
   "sections": [
    {"anchor": "contexto", "title": "Contexto", "level": 2, "tokens": 160, "summary": "..."},
    ...
   ]
  },
  ...
 ]
}
```

`children` segue a ordem dos links no pai. Versionado junto com os docs; `zk validate` acusa `index.stale` se ficou para trás. O coletor nunca lê este arquivo (relê o front matter).

## Coletor `knowledge`

A cada 1 h, por projeto com caminho: `.docs/` passou a ser **recursivo** (mesma caminhada do zk); ADRs e runbooks seguem como antes. Para cada arquivo de `.docs/`: título (do front matter ou do `# `), `doc_id`, `doc_kind`, `summary`, `tags`, `parent`, `status`, `updated`, tokens, sha256, posição entre irmãos e os problemas do `zk validate` daquele arquivo (até 10). O mapa de seções (`##` e `###`: âncora, título, bytes, tokens) vai para `knowledge_sections`. **O corpo nunca é guardado.** Título, summary, títulos de seção e mensagens passam por `redact`; se o título muda na redação, a âncora guardada vem do título redigido. Ids que trocam de arquivo entre coletas não quebram o índice único. Projeto com erro de conhecimento ganha um aviso na execução do coletor. Se a leitura do zk ou a listagem de `.docs/` falhar, o índice de `.docs/` da coleta anterior fica intacto (ids e seções). Raízes extras de `.docs/zk.json` entram como `doc` (caminhada `zk.walk_all`), menos `docs/adr/` e `docs/runbooks/`, que continuam `adr` e `runbook`; sem a configuração, as linhas delas saem na coleta seguinte. A biblioteca separa `zk.walk` (só `.docs/`, usada pelo executor para achar arquivo novo) de `zk.walk_all` (`.docs/` e raízes extras).

## Rotas de leitura

Contrato completo em [api.md](../api.md); resumo:

| Rota | Fonte | Devolve |
| --- | --- | --- |
| `GET /api/knowledge` | banco | a lista antiga, com os campos novos (`doc_id`, `doc_kind`, `summary`, `tags`, `parent`, `status`, `updated`, `tokens`) |
| `GET /api/knowledge/tree?project=&depth=` | banco | árvore por projeto, órfãos e legados, com tokens |
| `GET /api/knowledge/search?q=&tag=&project=&kind=&status=&limit=` | banco | nós e seções que casam, com tokens |
| `GET /api/knowledge/doc/{id}?project=&section=&toc=` | arquivo | nó inteiro, seção ou só o mapa |
| `GET /api/knowledge/doc?project=&path=&section=&toc=` | arquivo | o mesmo por caminho indexado |

Gestão (fase 2): `POST /api/knowledge/validate`, `POST|GET /api/knowledge/changes` e `approve|reject`, gravação pelo executor `docs_write` ([gestao.md](gestao.md)); `zk.overlay` valida o corpus proposto sem gravar.

Nas rotas `doc`, `writable` diz se a gestão pode gravar o arquivo (`false` fora de `.docs/`, na raiz extra: a tela desliga os botões e mostra "Somente leitura"); `kind` é o do front matter e `source` é a origem (`adr`, `doc`, `runbook`); na lista antiga, `kind` continua sendo a origem e o do front matter vem em `doc_kind`.

## Banco

`knowledge_docs` ganhou `doc_id`, `doc_kind`, `summary`, `tags_json`, `parent_id`, `status`, `updated`, `tokens`, `sha256`, `issues_json`, `child_order` (migração por coluna, idempotente) e o índice único parcial `(project_id, doc_id) WHERE doc_id IS NOT NULL`. Tabela nova `knowledge_sections` (apaga em cascata com o doc) e, na gestão, `knowledge_changes`. Detalhe em [modelo-dados.md](../modelo-dados.md).

## Distribuição do zk

A fonte é `zk/` no z-cockpit. As outras cópias são geradas e devem ser idênticas: o arquivo único `zk` no z-vault e no cubu_bot, `/usr/local/bin/zk` e a cópia implantada em `/opt/z-cockpit/app/zk` (usada pelo executor de docs).

```sh
python3 deploy/zk-sync.py            # confere todas (sai 1 se alguma ficou para trás)
python3 deploy/zk-sync.py --apply    # atualiza as cópias nos outros repositórios (depois: commit lá)
sudo python3 deploy/zk-sync.py --host  # também o comando do servidor e a cópia implantada
```

**Mudou algo em `zk/`? Rode os três.** Em 07/12/2026 uma cópia implantada antiga regravou o índice no formato velho.
