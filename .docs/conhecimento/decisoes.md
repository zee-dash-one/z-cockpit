---
id: cockpit.conhecimento.decisoes
title: "Decisões do conhecimento em níveis (06/12/2026)"
summary: "Por que arquivos versionados, árvore por parent, parser próprio, índice versionado, código no cockpit, leitura do arquivo na rota doc; e onde o desenho desviou do pedido."
kind: decision
tags: [conhecimento, decisao, zk]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-06
---

# Decisões do conhecimento em níveis (06/12/2026)

## Contexto

Decisões tomadas ao desenhar e implementar a base (o Hil pode mudar qualquer uma). As que vieram prontas do orquestrador estão marcadas; as demais são refinamentos desta etapa. Desvios do pedido em [Desvios](#desvios); o que falta em [Pendências](#pendências).

## Decisões

1. **Fonte da verdade = Markdown versionado** em `.docs/` de cada repositório (orquestrador). Legível offline por qualquer agente; o banco do cockpit é cache derivável. O glossário passou a dizer isso.
2. **Árvore pelo `parent` (id), não pela pasta.** Mover arquivo não quebra a árvore e o id fica estável. A pasta é convenção (`cofre.md` + `cofre/`).
3. **Espaço de nomes = id da raiz.** Todo id começa com o id do `.docs/INDEX.md` (`cockpit.`); z-vault e cubu_bot terão o seu, e os ids não colidem entre projetos.
4. **Parser próprio e mínimo.** Só `chave: valor` e `[a, b]`; nada de YAML genérico (sem `yaml.load`, sem tags, âncoras ou blocos). Um valor que o YAML leria diferente exige aspas, então outro leitor YAML enxerga o mesmo.
5. **`## Contexto` obrigatório** como primeira seção: é o "contexto no arquivo" do pedido e o que o agente lê para decidir se desce.
6. **Orçamento é erro no nó e aviso no legado.** Converter significa caber; o legado não quebra a suíte enquanto não é convertido.
7. **`_index.json` versionado, só com nós válidos e sem data.** Agente sem a CLI usa `jq`/`grep`; doc legado editado não deixa o índice velho. A frescura é cobrada pelo `zk validate`, não por teste da suíte (outro agente editando um doc não deve deixar a suíte vermelha).
8. **Código em `zk/` dentro do z-cockpit** (orquestrador pediu a escolha). O deploy só copia o cockpit, e o coletor precisa da mesma regra da CLI; `z-skills` é acervo de skills dos bots e `packages/` está fora desta etapa. A CLI roda por caminho em qualquer repositório; extrair para repositório próprio quando o segundo projeto adotar.
9. **A rota `doc` lê o arquivo no pedido; o banco guarda só metadados e o mapa de seções.** Mantém a regra "o conteúdo nunca é guardado" (e o teste dela) e evita segredo copiado para o banco. Defesas: o caminho vem só da linha do índice, é recusado se absoluto, com `..` ou fora do projeto depois de resolvido; arquivo regular, até 256 KB, UTF-8; id relido diferente do pedido dá 409. Não verificado em produção: a unidade HTTP tem `ProtectSystem=strict` (leitura permitida) e `zcockpit` está no `zdev`.
10. **Tokens = bytes / 3,5**, arredondado para cima: estimativa conservadora para português.
11. **Nomes na API:** nas rotas novas `kind` é o do front matter e `source` a origem; na lista antiga `kind` segue sendo a origem (a tela atual depende disso) e o do front matter vem em `doc_kind`.
12. **Seções guardadas só com título redigido**; se a redação mudar o título, a âncora guardada vem do título redigido (nada de segredo no banco, nem em minúsculas).
13. **Raízes extras por configuração, só leitura** (06/12/2026, ao converter o cubu_bot): `docs/` do cubu_bot é citada por código e por arquivos de outros agentes; movê-la para `.docs/` quebraria links que não podem ser corrigidos agora. `.docs/zk.json` declara a pasta; falha fechada; a gestão continua gravando só em `.docs/` e a tela avisa "Somente leitura". Testes: `tests/blue/test_zk_extra_roots_blue.py`, `tests/red/test_zk_extra_roots_attack.py`. Regras em [esquema.md](esquema.md#raízes-extras).
14. **`_index.json` de linhas curtas** (06/12/2026): num teste de bancada, agentes simples rodaram `grep -rn <termo> .` e a linha de um nó inteiro (até 13.140 caracteres) entrou na saída, ~9 mil tokens numa pergunta. Não dá para impedir o `grep`, então o índice virou um campo por linha, seções uma por linha, listas curtas numa linha, e nenhuma linha passa de ~240 caracteres. JSON continua válido e com o mesmo conteúdo lógico; título de seção acima de 80 caracteres é truncado com `…` (determinístico). `build --check` e `validate` comparam com a nova renderização, então índice no formato velho aparece como desatualizado até um `zk build`. Testes: `tests/blue/test_zk_index_lines_blue.py`, `tests/red/test_zk_index_lines_attack.py`. Formato em [ferramentas.md](ferramentas.md#o-índice-_indexjson).

## Desvios

- **L2 no caminho antigo:** os pilotos viraram índice no próprio arquivo (`cofre.md`, `agendamento.md`) com filhos em `cofre/` e `agendamento/`, em vez de `<área>/INDEX.md`. Motivo: o `AGENTS.md` (que esta etapa não pode alterar), a tela e outros docs linkam esses caminhos. Área nova pode usar `<área>/INDEX.md`.
- **Pilotos divididos:** `cofre.md` (14 KB) e `agendamento.md` (37 KB) passavam do orçamento de 12 KB; viraram índice mais filhos, com o texto movido e não reescrito. O link de `api.md` para a âncora da fase 2 foi corrigido.
- **`.docs/README.md` ficou** (é a ordem de leitura do `AGENTS.md`) e aponta para o `INDEX.md`.
- **Nome da CLI:** `zk` (z-knowledge), curto para digitar.

## Pendências

- Converter os 20 docs legados (lista no [INDEX](../INDEX.md)); vários passam do orçamento e precisam virar área.
- Regra no `AGENTS.md` (o orquestrador acrescenta) e a mesma regra no z-vault e no cubu_bot (cubu_bot convertido em 06/12/2026, com `docs/` como raiz extra).
- Fase 2 de gestão: servidor pronto em 06/12/2026 ([gestao.md](gestao.md)); faltam a tela, a instalação da unidade e a regra no `AGENTS.md`.
