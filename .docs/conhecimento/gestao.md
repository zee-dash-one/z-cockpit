---
id: cockpit.conhecimento.gestao
title: "Gestão dos docs: criar, alterar e excluir (fase 2, desenho)"
summary: "Desenho da tela e do caminho de gravação dos docs pelo cockpit: só o hil, caminho em allowlist, validação antes, conflito por hash, commit git e auditoria. Nada disto está implementado."
kind: plan
tags: [conhecimento, gestao, seguranca, jobs]
parent: cockpit.conhecimento
status: draft
updated: 2026-12-06
---

# Gestão dos docs: criar, alterar e excluir (fase 2, desenho)

## Contexto

**Pendência, não implementado.** Nesta etapa o cockpit só lê. Este nó desenha a escrita pelo menor privilégio possível: o handler HTTP nunca grava arquivo; ele guarda um pedido, e um executor dedicado (job de tipo novo, aprovado pelo `hil`) valida, grava e faz commit. Verificado: [Fatos do host](#fatos-do-host). Proposta: [Caminho de gravação](#caminho-de-gravação). Impacto na regra de jobs: [Impacto no AGENTS.md](#impacto-no-agentsmd).

## A tela

- Árvore à esquerda (`/api/knowledge/tree`), nó à direita com o mapa de seções e os problemas do `zk validate`.
- **Criar:** escolhe o pai, o id é sugerido como `<pai>.<slug>`, o caminho como `<pasta do pai>/<slug>.md`; formulário do front matter (campos do [esquema](esquema.md)) e corpo com o modelo de Contexto já preenchido.
- **Alterar:** editor do arquivo inteiro (front matter e corpo) com prévia da validação antes de salvar.
- **Excluir:** só nó sem filhos e nunca o `INDEX.md` raiz; pede confirmação com o id.
- Cada gravação mostra o pedido (pendente, aprovado, gravado, falhou) e o commit resultante.

## Fatos do host

Verificado em 06/12/2026, sem mudar nada:

- `/data/git/z-one` e os repositórios são `melchior:zdev`, modo `2775` (grupo com escrita, setgid); `zcockpit` está no grupo `zdev`. A permissão de arquivo **já** deixaria o `zcockpit` escrever.
- Quem impede é o systemd: `z-cockpit.service` (HTTP), `-collect`, `-runner` e `-tick` têm `ProtectSystem=strict` e `/data/git/z-one` só em leitura. Isso fica como está.
- O coletor git já usa `-c safe.directory=<repo>` e `-c core.hooksPath=/dev/null` (os repositórios são do `melchior`).

## Caminho de gravação

1. **Pedido (HTTP):** `POST /api/knowledge/changes` com `{project, op: create|update|delete, path, base_sha256, content}`. Só o `hil` com sessão `local` própria (mesma dependência do reveal e das rotinas; agente e sessão emprestada: 403). O handler valida tudo (abaixo) e grava uma linha em `knowledge_changes` (conteúdo até 64 KB, nunca executa nada). Corpo acima de 16 KB exige subir o `client_max_body_size` só nesta rota no nginx (decisão do Hil).
2. **Aprovação:** o próprio ato do `hil` é a aprovação (`approved_by = hil`), como nas permissões; nenhum agente cria pedido.
3. **Executor:** job `docs_write` executado por uma unidade oneshot nova, `z-cockpit-docs-writer.service`: `User=zcockpit`, `UMask=0002`, `PrivateNetwork=yes`, `ProtectSystem=strict`, `ReadWritePaths` só em `/opt/data/z-cockpit` e, por repositório cadastrado, `<repo>/.docs` e `<repo>/.git` (lista fixa na unidade, mudada só pelo Hil).
4. **Gravação:** relê o pedido, revalida, confere `sha256` atual igual a `base_sha256` (senão `conflito`, nada gravado), grava atômico (temporário com `O_NOFOLLOW` e `rename`), roda `zk build`, e faz `git -c safe.directory=<repo> -c core.hooksPath=/dev/null -c commit.gpgsign=false commit --only -- <arquivo> .docs/_index.json` com autor do Hil e mensagem `docs(<id>): <op> via cockpit`. `--only` garante que nada já preparado no repositório entra junto. Sem push (fica com quem publica o repositório).
5. **Auditoria:** evento `knowledge.change` em `pipeline_events` (ator, projeto, id, caminho, op, sha antes e depois, commit), sem o conteúdo; a coleta `knowledge` é pedida em seguida.

## Validações antes de gravar

Repetidas no handler e no executor: projeto com `local_path`; caminho relativo dentro de `.docs/`, só `[A-Za-z0-9._-]` por parte, termina em `.md`, sem `..`, sem começar por `.` ou `_`, até 4 pastas; nenhuma parte existente é symlink; front matter válido e conteúdo dentro do orçamento (`zk.parse_doc` e as regras do [esquema](esquema.md)); id único e pai existente no corpus resultante; `create` exige arquivo ausente, `update` e `delete` exigem `base_sha256` igual ao atual. `delete` recusa a raiz e nó com filhos e é um `git rm` com commit: recuperável com `git revert`.

## Impacto no AGENTS.md

A allowlist de jobs é fechada em quatro tipos. A gestão exige um quinto, `docs_write`, com regras próprias. Texto proposto (o Hil decide):

> A allowlist de jobs é fechada: `run_agent`, `deploy`, `restart_service`, `backup` e `docs_write`. `docs_write` só nasce de um pedido do `hil` com sessão local própria na tela de conhecimento (o pedido é a aprovação), grava só dentro de `.docs/` de um repositório cadastrado na unidade `z-cockpit-docs-writer`, valida com o zk antes, nunca empurra (push) e sempre gera commit e evento.

## O que a tela precisa do servidor

- Já existe: `tree`, `search`, `doc` (com `sha256`, `toc`, `issues`, `stale_index`).
- Falta (fase 2): `POST /api/knowledge/validate` (só valida um conteúdo e devolve os problemas, sem gravar; pode vir antes do resto); `POST /api/knowledge/changes` e `GET /api/knowledge/changes`; tabela `knowledge_changes`; job `docs_write` e a unidade; evento `knowledge.change`; lista de repositórios graváveis.

## Fora da fase 2

Edição concorrente em tempo real, mover ou renomear id pela tela (exige trocar todo `parent` e link que cite), editar `AGENTS.md`, push automático e escrita em repositório sem `.docs/INDEX.md`.
