---
id: cockpit.conhecimento.consumo
title: "Guia de consumo: como ler só o necessário"
summary: "Como um agente acha e lê só o trecho que precisa: começar no L1, descer pelo summary e tags, ler o mapa de seções antes, preferir a seção. CLI zk, jq e API."
kind: guide
tags: [conhecimento, agentes, zk, consumo]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-07
---

# Guia de consumo: como ler só o necessário

## Contexto

Leia antes de abrir qualquer doc de `.docs/`. Regra de ouro: **nunca carregue a pasta inteira**; desça um nível por vez e só quando o `summary` ou as `tags` disserem que o assunto está ali. Passos em [Passo a passo](#passo-a-passo); comandos em [CLI](#cli-offline); sem a CLI, [jq e grep](#sem-a-cli-jq-e-grep); pelo cockpit, [API](#pela-api-do-cockpit).

## Passo a passo

1. **Mapa (L1):** `zk tree --summary` (ou abra `.docs/INDEX.md`). Escolha a área pelo "quando ler".
2. **Candidatos:** `zk find --q <termos>` (busca também no corpo e já aponta a seção) ou `zk find --tag <tag>`. A saída já traz tokens.
3. **Mapa do nó antes do nó:** `zk show <id> --toc` lista as seções com tokens e uma linha cada.
4. **Leia o mínimo:** `zk show <id>#<âncora>`. Doc inteiro só se for pequeno (até uns 3 mil tokens) e você precisar de tudo.
5. **Pare** quando tiver o que precisa. Cite `id#âncora` no relatório ou no commit, não o arquivo inteiro.

Doc legado (sem front matter, como `api.md` com 64 KB): sempre `--toc` primeiro e `--section` depois; ele aparece em `zk find --legacy` e no fim de `zk tree --legacy`.

## Receita de 3 comandos (use no lugar do grep)

```sh
zk find --q <termos>                  # 1. o nó e a seção certos, com tokens e um trecho
zk show <id> --toc                    # 2. o mapa do nó (só se precisar)
zk show <id> --section <âncora>       # 3. só a seção
```

`grep -r` em `.docs/` custa **7 a 12 mil tokens por pergunta** (mede-se em bancada); `zk find` custa **menos de 1,5 mil** (saída de ~1.500 caracteres no máximo). Exemplo real (o conteúdo existe no corpo, não no título):

```
$ zk find --q "batimento rotina"
cockpit.agendamento.fase1  ~1.7k tk  [decision] Implementação da fase 1 (05/12/2026)
  cockpit.agendamento.fase1#decisões  ~1.4k tk  `retry_delays_min`; por rotina, `max_retries` de 0 a 3 ...
cockpit.agendamento.operacao  ~2.0k tk  [reference] Rotinas: execução, falhas, recursos e fases
  cockpit.agendamento.operacao#contrato-dos-agentes  ~124 tk  2. envia **batimento** em execuções longas;
  cockpit.agendamento.operacao#recursos-e-desempenho  ~416 tk  - **Padrão de timeout:** **30 minutos sem batimento** ...
(... mais nós; a saída real tem ~1,4 mil caracteres)
```

→ `zk show cockpit.agendamento.operacao --section recursos-e-desempenho` (~0,4k tokens). Regras da busca: todos os termos precisam aparecer no nó; se nenhum nó tiver todos, a lista vem com a linha `(correspondência parcial: nenhum nó tem todos os termos)`; palavras de 1 letra são ignoradas e a consulta é cortada em 12 termos / 200 caracteres. Sem resultado: `zk tree --depth 2` e termos alternativos (sinônimo, singular, radical).

## Como ter o zk (vale para pessoas e agentes)

| Onde você está | Comando |
| --- | --- |
| na raiz do z-cockpit, z-vault ou cubu_bot (inclusive clone ou contêiner) | `python3 zk <ação>` |
| em qualquer pasta do z-server-01, qualquer usuário | `zk <ação>` (usa o `.docs/` do repositório onde você está) |
| sem o repositório, só com o cockpit | `GET /api/knowledge/search?q=` e `GET /api/knowledge/doc/<id>` |

Precisa só de Python 3; não instala nada e não usa a rede.

**Adotar num projeto novo:** 1) copiar o arquivo `zk` para a raiz; 2) criar `.docs/INDEX.md` com o front matter de [esquema.md](esquema.md); 3) `python3 zk build && python3 zk validate`; 4) pôr no `AGENTS.md` o aviso "use `python3 zk find` antes de procurar"; 5) acrescentar o destino em `deploy/zk-sync.py` do z-cockpit.

## CLI offline

Só biblioteca padrão, sem rede; roda em qualquer repositório com `.docs/` (a raiz é achada subindo da pasta atual, ou `--root`).

```sh
ZK="python3 zk"                             # na raiz de qualquer repositório; no z-server-01 também vale: zk
$ZK tree --summary                         # árvore com summary e tokens
$ZK tree --from cockpit.agendamento --depth 1
$ZK find --tag cofre                       # filtra por tag (repita --tag para E)
$ZK find --q "reveal prod"                 # termos (E), sem acento e sem maiúscula; acha nó e seção, no corpo também
$ZK find --q batimento --limit 20          # mais nós (padrão 8, teto 50); --json para máquina
$ZK show cockpit.cofre.integracao --toc    # mapa de seções com tokens
$ZK show cockpit.cofre.integracao#reveal   # só a seção
$ZK show api.md --section erros            # doc legado por caminho
$ZK show cockpit.cofre --meta              # metadados em JSON (bytes, tokens, filhos)
$ZK --root ../z-vault tree                 # outro repositório
```

## Sem a CLI: jq e grep

`.docs/_index.json` é gerado do front matter (um campo por linha, linhas curtas, para o `grep -r` não despejar nós inteiros) e versionado junto com os docs.

```sh
jq -r '.docs[] | "\(.id)\t\(.tokens)\t\(.summary)"' .docs/_index.json   # catálogo
jq '.tags.cofre' .docs/_index.json                                         # ids por tag
jq -r '.docs[] | select(.id=="cockpit.cofre.integracao") | .sections[] | "\(.anchor)\t\(.tokens)\t\(.summary)"' .docs/_index.json
grep '"id": "cockpit.agendamento' .docs/_index.json                        # só a linha curta do id; use jq para o nó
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
2. `zk find --q reveal`: aponta `cockpit.cofre.integracao#reveal` com ~0,4k tokens.
3. `zk show cockpit.cofre.integracao --toc` (~0,3k tokens): confirma que o resto do nó não é preciso.
4. `zk show cockpit.cofre.integracao#reveal`: lido só isso.

Antes: o `cofre.md` inteiro (14 KB, ~4k tokens). Depois: ~1k tokens no total, contando os mapas.
