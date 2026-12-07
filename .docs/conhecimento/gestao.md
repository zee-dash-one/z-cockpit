---
id: cockpit.conhecimento.gestao
title: "Gestão dos docs: criar, alterar, excluir e mover (fase 2)"
summary: "Como a tela grava docs: pedido do hil, aprovação, job docs_write no executor próprio, validação do zk, conflito por hash e commit. Leia antes de mexer na gestão ou na tela de edição."
kind: reference
tags: [conhecimento, gestao, seguranca, jobs]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-06
---

# Gestão dos docs: criar, alterar, excluir e mover (fase 2)

## Contexto

**Servidor implementado em 06/12/2026; tela e instalação pendentes.** O handler HTTP nunca grava arquivo: ele valida e guarda um pedido; um executor próprio (job `docs_write`, unidade `z-cockpit-docs-writer`, usuário `zcockpit`, sem rede) revalida, grava em `.docs/`, refaz o `_index.json` e faz o commit. Fluxo em [Fluxo](#fluxo); regras em [Operações](#operações-e-regras); executor em [Executor](#executor); contrato das rotas em [api/conhecimento.md](../api/conhecimento.md#gestão-dos-docs-fase-2). Código: `server/knowledge_ops.py`, `server/api_knowledge_changes.py`, `server/docs_writer.py`.

## Fluxo

1. **Validar (opcional, qualquer autenticado):** `POST /api/knowledge/validate` devolve os problemas por código e linha, sem gravar. A tela chama a cada edição; um agente usa para conferir uma sugestão.
2. **Propor (só o `hil`, sessão local própria):** `POST /api/knowledge/changes` com `{project, reason, ops}`. O servidor valida de novo, grava a linha em `knowledge_changes` (conteúdo só enquanto aberta) e um job `docs_write` em `requested` com payload `{change_id, plan_sha256}`.
3. **Aprovar:** `POST /api/knowledge/changes/{id}/approve` (mesma regra). Revalida contra o disco (409 se o arquivo mudou) e passa o job a `approved`. Rejeitar: `/reject`. Sem decisão em 24 h: `expired`.
4. **Gravar:** o executor pega o job aprovado, revalida tudo e faz o commit. A mudança vira `applied` (com `commit`) ou `failed` (com `result_code`). O conteúdo é apagado do banco no estado final; a coleta `knowledge` é pedida em seguida.

Exemplo, criar um nó e linkar no pai (o pai precisa linkar o filho para a árvore ficar navegável):

```json
{"project": "z-cockpit", "reason": "passo a passo do zk",
 "ops": [{"op": "create", "path": ".docs/conhecimento/passos.md", "content": "---\nid: cockpit.conhecimento.passos\n..."},
         {"op": "update", "path": ".docs/conhecimento.md", "content": "...", "base_sha256": "<sha256 lido>"}]}
```

## Operações e regras

| `op` | Campos | Regra |
| --- | --- | --- |
| `create` | `path`, `content` | arquivo ausente |
| `update` | `path`, `content`, `base_sha256` | conteúdo diferente do atual |
| `delete` | `path`, `base_sha256`, `reparent_children_to?` | nunca a raiz; nó com filhos só com o destino dos filhos |
| `move` | `path`, `new_path`, `base_sha256`, `content?` | mesmo id em outro arquivo; nunca a raiz |

- **Caminho:** relativo ao repositório, começa com `.docs/`, termina em `.md`, partes `[A-Za-z0-9._-]` sem começar por `.` ou `_`, até 4 pastas, sem `..`, `.` ou `//`, até 200 caracteres; nenhuma parte existente pode ser symlink. `_index.json` nunca é caminho de operação (o executor o refaz).
- **Conteúdo:** até 16 KB, UTF-8, só LF (sem CR nem controle). Precisa virar um nó válido: front matter do [esquema](esquema.md) (legado sem front matter é recusado), `## Contexto`, orçamento.
- **Validação:** o corpus resultante é montado só na memória (`zk.overlay`) e comparado com o atual. Recusa todo **erro novo** do zk (em qualquer arquivo) e todo erro em arquivo escrito; avisos voltam para a tela. Excluir uma folha que o pai linka dá `link.broken` no pai: a mudança precisa alterar o pai junto. Mover idem para quem linka o arquivo antigo.
- **Filhos:** `delete` com `reparent_children_to: <id>` faz o servidor reescrever a linha `parent:` de cada filho (operações extras com `auto: true`, cada uma com o `base_sha256` lido no pedido). Destino inexistente, o próprio nó ou um descendente: 422.
- **Conflito:** `base_sha256` diferente do arquivo atual dá 409 (`conflict.base`); a tela relê e refaz.
- **Limites:** até 10 operações (40 com os filhos), corpo até 64 KB, 20 mudanças abertas por projeto (429). Texto com cara de segredo vira aviso `content.secret_suspect`.

## Executor

`python -m server.docs_writer --once` (só biblioteca padrão, `zk` e o git por linha de comando), um processo por vez (`flock`). Por job:

1. Job e mudança batem (mudança `approved`, mesmo job, `plan_sha256` recalculado igual). Senão `interno`.
2. Repositório: slug em `COCKPIT_DOCS_WRITE_REPOS`, pasta real igual à do pedido e direto em `COCKPIT_REPOS_BASE`, `.git` pasta comum, sem `index.lock`, merge, rebase ou cherry-pick, HEAD num ramo. O dono do repositório tem de continuar com escrita no que for criado ([Fatos do host](#fatos-do-host)). Senão `repositorio`.
3. **`.docs/` inteira limpa** (índice igual ao HEAD, disco igual ao índice, sem `.md` novo): o `_index.json` deriva da pasta toda e vai no commit. Comparação por hash de blob calculado no Python, sem `git status`. Senão `sujo`. Com [raízes extras](esquema.md#raízes-extras), cada uma também precisa estar limpa (o índice deriva delas) e `.docs/zk.json` novo sem commit é recusado; mas **nada é gravado nelas**: caminho de operação só em `.docs/`, e excluir um nó cujo filho mora na raiz extra é recusado (`delete.read_only`).
4. Revalida as operações (mesma função da API). Arquivo mudou: `conflito`; regra do zk: `validacao`.
5. Grava por descritor de pasta (`O_NOFOLLOW` em cada parte, temporário `O_EXCL` e `rename`), refaz o `_index.json` e confere de novo os arquivos escritos.
6. Commit por comandos de baixo nível: `hash-object -w --no-filters`, índice temporário a partir do HEAD, `write-tree`, `commit-tree`, conferência de que o commit tem exatamente esses caminhos, entradas desses caminhos no índice real e `update-ref` com o valor antigo (se o HEAD andou, falha). Hooks (`core.hooksPath=/dev/null`), fsmonitor e filtros do repositório são anulados. Autor e committer: `user.name`/`user.email` do repositório. Mensagem `docs(<id>): <op> via cockpit` com motivo, número da mudança e quem aprovou. Sem push.
7. Qualquer falha depois de gravar restaura arquivos, pastas criadas e índice real (`git`). Erro e log redigidos, sem conteúdo.

Desfazer depois: `git revert <commit>` (o evento e a nota do job dizem qual).

Job encerrado fora do executor (runner genérico marcou abandonado após 2 h, unidade morta no timeout): a mudança `approved` vira `failed`/`interno` na próxima leitura ou volta do executor, com o conteúdo apagado. Se ele morreu entre gravar e mover a ref, `.docs/` fica suja e os próximos jobs falham `sujo` até o Hil conferir (falha fechada).

## Fatos do host

Verificado em 06/12/2026, sem mudar nada:

- `/data/git/z-one` e os repositórios são `melchior:zdev`, pastas `2775` (setgid); `zcockpit` está no `zdev`.
- **`melchior` não está no `zdev`** (está no `zcockpit`). Tudo o que o `zcockpit` criar (pasta de objeto em `.git/objects/xx`, pasta nova em `.docs/`, arquivo regravado) fica `zcockpit:zdev`, e o `melchior` perderia a escrita. Por isso o executor confere e **recusa** enquanto o dono do repositório não estiver no grupo dos arquivos criados. Decisão do Hil: `usermod -aG zdev melchior` (ver `deploy/README.md`).
- As unidades atuais têm `ProtectSystem=strict` e `/data/git/z-one` só leitura; só a unidade nova ganha escrita, e só em `.docs` e `.git` (com `hooks`, `config` e `info` ainda só leitura).

## Como um agente sugere uma mudança

Agente não propõe nem aprova (`POST /api/knowledge/changes` e a aprovação dão 403 para token de agente e sessão emprestada). Ele pode: ler pelos `GET /api/knowledge*`, conferir o texto com `POST /api/knowledge/validate` e abrir uma tarefa `proposta` (`POST /api/tasks`) com o caminho, o motivo e o texto sugerido. O Hil abre a tela, revisa e propõe.

## Impacto no AGENTS.md

Texto proposto para a regra de jobs (o orquestrador aplica):

> A allowlist de jobs é fechada: `run_agent`, `deploy`, `restart_service`, `backup` e `docs_write`. `docs_write` só nasce de um pedido do `hil` com sessão local própria na gestão de docs (`POST /api/knowledge/changes`), só é aprovado em `POST /api/knowledge/changes/{id}/approve` (mesma regra) e só roda no executor `z-cockpit-docs-writer`: grava só em `.docs/` dos repositórios da lista fixa, valida com o zk antes, recusa `.docs/` com alteração não commitada, gera sempre um commit só com esses caminhos e um evento, e nunca faz push. Nenhum outro caminho (produtor, modelo, rotina, despacho, runner genérico) aceita `docs_write`. Agentes só sugerem (validar e abrir tarefa `proposta`).

## Desvios do desenho e pendências

- **Dois passos em vez de "o pedido é a aprovação":** o job nasce `requested` e o Hil aprova à parte, como todo job (pedido explícito desta etapa). A tela pode chamar os dois em seguida.
- **Mover e renomear entraram** (o desenho deixava fora): mover mantém o id; renomear id é um `update` cujo resultado o zk valida (filhos e links precisam vir na mesma mudança).
- **Commit sem `git commit --only`:** os comandos de baixo nível dão a mesma garantia (só os caminhos da mudança, nada já preparado entra) sem rodar hook nem filtro do repositório.
- **Mais restrito que o desenho:** recusa `.docs/` com qualquer alteração não commitada, não só nos mesmos caminhos (o `_index.json` vem da pasta toda).
- Pendências (Hil): instalar a unidade e a variável `COCKPIT_DOCS_WRITE_REPOS`; `melchior` no `zdev`; `client_max_body_size` de 64k só em `/cockpit/api/knowledge/` no nginx (hoje 16k corta textos maiores); regra no `AGENTS.md`; a tela (outro agente).
- Fora: edição em tempo real, editar `AGENTS.md`, push automático, repositório sem `.docs/INDEX.md`.
