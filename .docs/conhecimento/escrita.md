---
id: cockpit.conhecimento.escrita
title: "Guia de escrita: um bom nó"
summary: "Como escrever ou converter um doc: manter a ideia geral, resolver ponto a ponto, com exemplos, de forma progressiva. Checklist, Contexto, ids e tags, quando dividir, antes e depois."
kind: guide
tags: [conhecimento, agentes, escrita, docs]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-06
---

# Guia de escrita: um bom nó

## Contexto

Vale para todo agente que ajuda o Hil a construir esta documentação. Princípio do Hil: **manter a ideia geral, resolver ponto a ponto, com exemplos, de forma progressiva**. Este nó traz o princípio aplicado, o checklist, o modelo de Contexto, a regra de ids e tags, quando dividir, um antes e depois real e o fluxo de trabalho. Regras formais (campos, limites, códigos de erro) em [esquema.md](esquema.md).

## O princípio, aplicado

1. **Ideia geral:** cada nó começa dizendo para que serve e onde fica cada detalhe. Quem lê só o Contexto já sabe se continua.
2. **Ponto a ponto:** uma seção, um assunto. Se a seção trata de duas coisas, vire duas seções; se o nó trata de duas áreas, vire dois nós.
3. **Com exemplos:** toda regra que muda comportamento traz um caso concreto (comando, payload, tabela, antes e depois).
4. **Progressivo:** do geral para o detalhe. O pai resume e aponta; o filho detalha. Nunca repita o detalhe no pai.

## Checklist de um bom nó

- [ ] Front matter completo e válido (`zk validate` sem erro).
- [ ] `summary` responde "o que é e quando ler" em até 200 caracteres.
- [ ] `# Título` igual ou próximo do `title`; o primeiro `## ` é `## Contexto`.
- [ ] Contexto com 3 a 6 linhas: o que é, estado, quando ler, onde está cada detalhe (links).
- [ ] Seções curtas (até 6 KB) com títulos que funcionam como âncora (`#reveal`, `#rotação`).
- [ ] Separa **verificado**, **decisão** e **pendência** (regra 6 do `AGENTS.md`).
- [ ] Links relativos que existem (`zk validate` confere arquivo e âncora).
- [ ] Índice (`kind: index`) linka todos os filhos, em ordem de leitura, com "quando ler".
- [ ] Dentro do orçamento: índice até 4 KB, nó até 12 KB.
- [ ] `updated` com a data da mudança; `_index.json` regerado no mesmo commit.

## Como escrever o Contexto

Modelo (troque o que está entre `<>`):

```markdown
## Contexto

<O que é, em uma frase>. <Estado: no ar desde X / proposta / fase 2>. <Quando ler: ao mexer em Y>.
<Onde está cada detalhe: [regras](#regras), [falhas](#falhas), filho [z](z.md)>.
```

Exemplo real (`cockpit.cofre`): "Cofre para credenciais de projeto (dev, homol e prod), separado do cofre de login do CUBU. [...] No ar desde 05/12/2026. O cockpit guarda só metadados." Sem histórico, sem justificativa longa: isso fica nas seções ou num nó `decision`.

## Ids e tags

- **id** = `<raiz>.<área>[.<assunto>]`, minúsculas, dígitos, `.` e `-`: `cockpit.cofre.integracao`. A raiz do repositório é o id do `.docs/INDEX.md` (`cockpit`, depois `vault`, `cubu`).
- O id é **estável**: mover o arquivo ou mudar o título não muda o id. Renomear id só com busca e troca de todo `parent` e link que o cite.
- **tags**: até 8, minúsculas sem acento (`seguranca`, não `segurança`), substantivos do assunto (`cofre`, `alertas`, `api`). Use `mapa` em índices. Reaproveite tags que já existem (`jq '.tags | keys' .docs/_index.json`).

| Bom | Ruim | Por quê |
| --- | --- | --- |
| `cockpit.agendamento.fase2` | `cockpit.Fase2-Alertas` | maiúscula |
| `cockpit.seguranca.auth` | `cockpit/seguranca/auth` | caminho não é id |
| `tags: [cofre, reveal]` | `tags: [Cofre, revelação de segredo]` | maiúscula, espaço, acento |

## Quando dividir

Divida quando o `zk validate` acusar `budget.doc` (nó acima de 12 KB, índice acima de 4 KB) ou quando o nó tratar de áreas que se leem em momentos diferentes. Como:

1. O arquivo antigo **continua no mesmo caminho** e vira o índice da área (`kind: index`): links de fora (inclusive do `AGENTS.md`) não quebram.
2. Os filhos vão para uma pasta com o mesmo nome: `cofre.md` e `cofre/integracao.md`, `cofre/desenho.md`.
3. **Mova o texto, não reescreva.** Acrescente só front matter, Contexto e, se preciso, um `## ` para separar assuntos. Conserte os links relativos (`api.md` vira `../api.md`).
4. Âncora citada de fora que mudou de arquivo: corrija o link de quem cita (`zk validate` mostra `link.anchor`).

## Antes e depois (exemplo real)

**Antes** (`cofre.md`, 14 KB, ~4k tokens): uma página com nota, integração, fronteira, componente, modelo, política, saúde e reveal; quem queria só o reveal carregava tudo.

**Depois:** índice com Contexto e mapa (2 KB) mais dois filhos.

```markdown
---
id: cockpit.cofre.integracao
title: "Cofre: integração implementada (fase 3 do zvault)"
summary: "O que está no ar desde 05/12/2026: cliente do broker, token, coletor vault, espelho de metadados, estados, reveal e pendências. Leia antes de mexer em segredos no cockpit."
kind: reference
tags: [cofre, segredos, zvault, reveal]
parent: cockpit.cofre
status: stable
updated: 2026-12-06
---
```

O mesmo foi feito com `agendamento.md` (37 KB): índice mais seis filhos (desenho, regras e alertas, operação, fase 1, fase 2, lacunas).

## Fluxo de trabalho

```sh
ZK="python3 /data/git/z-one/z-cockpit/zk"
$ZK validate --no-index     # durante a edição: erros e avisos
$ZK build                   # regera .docs/_index.json
$ZK validate                # antes do commit: inclui o índice em dia
git add .docs/<arquivos> .docs/_index.json
```

Converter um doc legado: escolha a área no `INDEX.md`, aplique este guia, tire a linha dele da tabela "A converter" e ponha na de áreas (ou no índice da área).
