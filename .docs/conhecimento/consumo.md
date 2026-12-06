---
id: cockpit.conhecimento.consumo
title: "Guia de consumo: como ler só o necessário"
summary: "Como um agente acha e lê só o trecho que precisa: começar no L1, descer pelo summary e tags, ler o mapa de seções antes, preferir a seção. CLI zk, jq e API."
kind: guide
tags: [conhecimento, agentes, zk, consumo]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-06
---

# Guia de consumo: como ler só o necessário

## Contexto

Leia antes de abrir qualquer doc de `.docs/`. Regra de ouro: **nunca carregue a pasta inteira**; desça um nível por vez e só quando o `summary` ou as `tags` disserem que o assunto está ali. Passos em [Passo a passo](#passo-a-passo); comandos em [CLI](#cli-offline); sem a CLI, [jq e grep](#sem-a-cli-jq-e-grep); pelo cockpit, [API](#pela-api-do-cockpit).

## Passo a passo

1. **Mapa (L1):** `zk tree --summary` (ou abra `.docs/INDEX.md`). Escolha a área pelo "quando ler".
2. **Candidatos:** `zk find --tag <tag>` ou `zk find --q "<palavras>" --sections`. A saída já traz tokens.
3. **Mapa do nó antes do nó:** `zk show <id> --toc` lista as seções com tokens e uma linha cada.
4. **Leia o mínimo:** `zk show <id>#<âncora>`. Doc inteiro só se for pequeno (até uns 3 mil tokens) e você precisar de tudo.
5. **Pare** quando tiver o que precisa. Cite `id#âncora` no relatório ou no commit, não o arquivo inteiro.

Doc legado (sem front matter, como `api.md` com 64 KB): sempre `--toc` primeiro e `--section` depois; ele aparece em `zk find --legacy` e no fim de `zk tree --legacy`.

## CLI offline

Só biblioteca padrão, sem rede; roda em qualquer repositório com `.docs/` (a raiz é achada subindo da pasta atual, ou `--root`).

```sh
ZK="python3 /data/git/z-one/z-cockpit/zk"
$ZK tree --summary                         # árvore com summary e tokens
$ZK tree --from cockpit.agendamento --depth 1
$ZK find --tag cofre                       # filtra por tag (repita --tag para E)
$ZK find --q "reveal prod" --sections      # sem acento e sem maiúscula; acha seções também
$ZK show cockpit.cofre.integracao --toc    # mapa de seções com tokens
$ZK show cockpit.cofre.integracao#reveal   # só a seção
$ZK show api.md --section erros            # doc legado por caminho
$ZK show cockpit.cofre --meta              # metadados em JSON (bytes, tokens, filhos)
$ZK --root /data/git/z-one/z-vault tree    # outro repositório
```

## Sem a CLI: jq e grep

`.docs/_index.json` é gerado do front matter (um nó por linha) e versionado junto com os docs.

```sh
jq -r '.docs[] | "\(.id)\t\(.tokens)\t\(.summary)"' .docs/_index.json   # catálogo
jq '.tags.cofre' .docs/_index.json                                         # ids por tag
jq -r '.docs[] | select(.id=="cockpit.cofre.integracao") | .sections[] | "\(.anchor)\t\(.tokens)\t\(.summary)"' .docs/_index.json
grep '"id": "cockpit.agendamento' .docs/_index.json                        # o nó inteiro numa linha
```

Para ler uma seção sem a CLI: `grep -n '^## ' arquivo.md` e depois `sed -n 'início,fimp' arquivo.md`.

## Pela API do cockpit

Só leitura, sempre com `bytes` e `tokens`; contrato em [api.md](../api.md) (seção do conhecimento).

```
GET /cockpit/api/knowledge/tree?project=z-cockpit&depth=1
GET /cockpit/api/knowledge/search?q=reveal&tag=cofre&project=z-cockpit
GET /cockpit/api/knowledge/doc/cockpit.cofre.integracao?project=z-cockpit&toc=1
GET /cockpit/api/knowledge/doc/cockpit.cofre.integracao?project=z-cockpit&section=reveal
GET /cockpit/api/knowledge/doc?project=z-cockpit&path=.docs/api.md&toc=1
```

## Exemplo

Tarefa: "mudar a regra do reveal do cofre".

1. `zk tree --depth 1` (~0,1k tokens): a área `cockpit.cofre` é a de segredos.
2. `zk find --q reveal --sections`: aponta `cockpit.cofre.integracao#reveal` com ~0,4k tokens.
3. `zk show cockpit.cofre.integracao --toc` (~0,3k tokens): confirma que o resto do nó não é preciso.
4. `zk show cockpit.cofre.integracao#reveal`: lido só isso.

Antes: o `cofre.md` inteiro (14 KB, ~4k tokens). Depois: ~1k tokens no total, contando os mapas.
