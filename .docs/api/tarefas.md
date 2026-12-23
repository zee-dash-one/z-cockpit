---
id: cockpit.api.tarefas
title: "API: tarefas e despacho"
summary: "CRUD de tarefas (S-NN e de projeto), aprovação de proposta e despacho para agente com tier. Leia ao criar, alterar ou despachar tarefa pela API."
kind: reference
tags: [api, tarefas, despacho, agentes]
parent: cockpit.api
status: stable
updated: 2026-12-23
---

# API: tarefas e despacho

> **TL;DR:** Rotas: `GET /api/tasks`, `GET /api/tasks/{id}`, `POST /api/tasks`, `PATCH /api/tasks/{id}`, `POST /api/tasks/{id}/approve`, `POST /api/tasks/{id}/dispatch` (só `hil`).

## Contexto

Tarefas de servidor e de projeto, filtros, criação, alteração, aprovação e o despacho que cria um job `run_agent`. Faz parte da referência da API: índice em [api.md](../api.md).

## Tarefas

Tarefas de **servidor** (`scope=servidor`) são genéricas, sem projeto, com código `S-01`, `S-02`… Tarefas de **projeto** (`scope=projeto`) ficam dentro de um projeto, com código `01`, `02`… Ver [glossario.md](../glossario.md).

### `GET /api/tasks?scope=&project=&status=&assigned_to=`

Lista tarefas. Filtros opcionais. `assigned_to=<slug>` filtra pelo responsável; `assigned_to=none` traz as sem responsável. Devolve `{ "tasks": [ … ] }`.

### `GET /api/tasks/{id}`

Uma tarefa, com o `body` (objetivo e checklist em markdown).

**Formato da tarefa:**

| Campo | Significado |
| --- | --- |
| `id` | identificador |
| `scope` | `servidor` ou `projeto` |
| `project` | slug do projeto, ou `null` no escopo servidor |
| `code` | código dentro do escopo |
| `title`, `body` | título e texto |
| `status` | `proposta`, `aberta`, `em_andamento`, `feita` ou `descartada` |
| `priority` | `alta`, `media`, `baixa` ou `null` |
| `depends_on` | lista de códigos do mesmo escopo |
| `origin` | `api:<autor>` ou `import:<arquivo>` |
| `proposed_by` | autor da proposta, quando houver |
| `assigned_to` | slug do agente responsável, ou `null` (sem responsável) |
| `created_at`, `updated_at`, `completed_at` | datas (UTC) |

### `POST /api/tasks` (escrita)

Cria uma tarefa ou uma proposta.

```json
{ "scope": "projeto", "project": "z-cockpit", "title": "Validar a SPA no navegador", "status": "aberta" }
```

- `status`: `aberta` (padrão) ou `proposta`. Uma proposta espera aprovação do Hil.
- `code`: opcional. Se vazio, é gerado (próximo número do escopo).
- `project`: obrigatório no escopo `projeto`, proibido no escopo `servidor`.
- `assigned_to`: opcional; slug de agente (veja `PATCH`). Agente só atribui se tiver `editar` no escopo (senão **403**).
- Resposta: **201** com a tarefa. **409** se o código já existe no escopo.

### `PATCH /api/tasks/{id}` (escrita)

Altera `title`, `body`, `status`, `priority`, `depends_on`, `assigned_to`, `routine` ou `parent`. Campos desconhecidos geram **422**; corpo vazio gera **400**.

- `assigned_to`: slug do responsável; `""` ou `null` limpa. O slug precisa estar em `jobs_core.AGENTS` (`claude`, `codex`, `gemini`, `opencode`, `agy`) ou ser de um agente ativo (não revogado); senão **422** `agente desconhecido`. Mudar `assigned_to` conta como `editar`: agente sem `editar` no escopo recebe **403**, inclusive para atribuir a si mesmo. Atribuir não executa nada. Gera evento `update` com `detail.assigned_to = [antes, depois]` e `message` ("atribuída a X" ou "sem responsável").
- Mudar para `feita` grava `completed_at`. Reabrir limpa o campo.
- `parent`: código da mãe no mesmo escopo. Anexa tarefa simples já existente, sem subtarefas, como subtarefa. O código e o `depends_on` atuais permanecem. A mãe vira `complexa` se ainda for simples. Erros: **404** mãe inexistente neste escopo; **422** filha que não é simples, filha com subtarefas, mãe que já é subtarefa ou recorrente, ou autoanexo; **409** mãe `feita` ou `descartada`, ou filha que já é subtarefa de outra. `kind` continua proibido no PATCH.
- Cada alteração gera um evento de auditoria (`create`, `propose`, `approve`, `update`, `complete`, `discard`).

### Tipos de tarefa: `kind`, `parent`, `routine`

Desenho em [cerebro-tipos-de-tarefa.md](../cerebro-tipos-de-tarefa.md). A leitura de toda tarefa traz `kind` (`tarefa`, `complexa` ou `recorrente`), `parent_id` e `routine_id`.

- `GET /api/tasks?kind=&parent=`: filtra por tipo ou pelas subtarefas de uma tarefa complexa (`parent` = código dela).
- `POST /api/tasks` aceita `kind` (padrão `tarefa`), `parent` (código da complexa; cria a subtarefa `<mãe>.NN`, que depende da anterior) e `routine` (nome; só com `kind: "recorrente"`). Erros: 404 mãe ou rotina inexistente; 422 mãe que é subtarefa ou recorrente, ou `parent` com `kind` diferente de `tarefa`, ou `routine` em tarefa que não é recorrente; 409 mãe já `feita` ou `descartada`.
- `PATCH /api/tasks/{id}` aceita `routine` (só em recorrente; vazio desliga) e `parent` (anexa tarefa simples existente; código e `depends_on` ficam). Mudar o estado de uma subtarefa recalcula o da mãe.
- Complexa lida: `progress` (`total`, `done`, `next`) e `subtasks`. Recorrente lida: `routine` (`name`, `enabled`, `trigger`).
- Despacho: tarefa complexa dá 409 (despache a subtarefa); subtarefa fora de ordem dá 409.

### Como citar uma tarefa: `ref` e `url`

Toda tarefa (na API e no contexto do agente) traz `ref` (`projeto#código`, ou `servidor#código`) e `url` (abre a tela de Tarefas já na tarefa, e na aba certa). O `code` sozinho (`05`) existe em todo projeto e o `id` é interno da API: quem fala com uma pessoa cita sempre o `ref` com o `url`. Os prompts de despacho mandam o agente fazer isso, também para documentos (id do nó e link `#/conhecimento/<id>`). A base do link vem de `COCKPIT_PUBLIC_URL`. A tela busca por `projeto#05`, `projeto/5`, `#05` ou `5`, e ordena a coluna Código pelo número.

### `POST /api/tasks/{id}/approve` (escrita)

Transforma uma proposta em tarefa `aberta`. Outros status geram **409**.

### `POST /api/tasks/{id}/dispatch` (escrita, só o humano `hil`)

**Estado da tarefa ao despachar:** assim que há job (esperando aprovação, na fila ou rodando) a tarefa vira `em_andamento`, e o evento
guarda `status: [anterior, "em_andamento"]`. Se o job não vai rodar (rejeitado, cancelado, expirado ou permissão revogada) e a tarefa não tem
outro job ativo, ela volta a `aberta`.

**Estado ao fim da execução** (`runner`): a tarefa vira `feita` quando o agente terminou bem **e** o relatório estruturado não traz itens em
NÃO FEITO nem em PRECISA DE VOCÊ. Com pendência, ela volta a `aberta` (como na falha), para uma nova rodada. Relatório fora do formato não
bloqueia, mas a tela marca "atenção".

Despacha a tarefa para um agente: cria um job `run_agent` que **nasce `requested`** e só roda depois de
`POST /api/jobs/{id}/approve`, **salvo** quando o agente tem permissão de execução vigente
(ver [Permissão de execução por agente](permissao-execucao.md#permissão-de-execução-por-agente-tarefa-40)): aí o job nasce `approved`,
com `approved_by = "permissão:<agente>"`. Corpo: `{"agent": "claude|codex|gemini|opencode|agy", "tier": "light|heavy"}` mais, opcionais,
`not_before` (agendamento) e `instruction` (até 800 caracteres, ver abaixo); qualquer outro campo (`prompt`, `cwd`, `project`…) ou tipo errado dá **422**.

- O servidor monta o prompt a partir de um texto fixo (`api_tasks.DISPATCH_PROMPT`) com a ref da tarefa, o título
  (redigido, sem quebras de linha, até 200), o slug e a pasta `<COCKPIT_REPOS_BASE>/<slug>`. **O texto da tarefa vai junto**,
  redigido (sem segredos) e entre as marcas `<<<TAREFA` … `TAREFA>>>`, depois das regras e como dado: o agente pode rodar num
  sandbox sem rede nem acesso à API local, e só com o ponteiro não leria o pedido. A API de contexto
  (`?project=<slug>`; tarefa de servidor usa `z-cockpit` e roda sem pasta) fica como complemento. Tudo cabe em 4000 caracteres: quando falta
  espaço, o texto da tarefa é o que é cortado (`[texto cortado]`).
- **Repetição.** Se a tarefa já teve execução, o prompt leva também o relatório da última (FEITO, NÃO FEITO, PRECISA DE VOCÊ e o git, até 900
  caracteres) e, com `instruction`, a nova instrução do Hil, entre `<<<REPETICAO` … `REPETICAO>>>`. `instruction` é redigida, sem as marcas
  (`TAREFA>>>`/`REPETICAO>>>` viram `... >>>`) e fica no evento `update` da tarefa. Com `instruction`, uma tarefa `feita` também pode ser despachada:
  ela volta a `em_andamento` (e `completed_at` é limpo). `descartada` e `proposta` continuam recusadas.
- Payload gravado: `{agent, tier, prompt, project, task_id, cwd_project}` (`cwd_project = slug`; tarefa de servidor: sem
  `cwd_project` e `project = null`). `summary` = `Tarefa <ref> → <agente>`, `requested_by` = `hil`.
- Se a tarefa não tem responsável, `assigned_to` vira o agente. Gera evento `update` com `message`, `job_id` e,
  quando houver, `assigned_to = [null, agente]`.
- Resposta 201: `{"task": {...}, "job": {...}, "approval": {"approved", "approved_by", "grant_id", "reason"}}`.
  `reason` diz por que o job espera o Hil (ex.: `sem permissão vigente`, `tier heavy fora da permissão`,
  `limite diário atingido (3/3)`) ou `dentro da permissão`. O evento da tarefa leva `approved_by`, `grant_id` e
  `auto_approval`.
- Erros: 403 token de agente ou outro usuário; 404 tarefa inexistente; 409 tarefa `proposta` ou `descartada`, ou `feita` sem
  `instruction` (sem instrução só `aberta` e `em_andamento`), ou código/slug fora do padrão; 422 corpo inválido; 429 fila de aprovação cheia.

**Autor:** é o principal autenticado (slug do token do agente, ou o usuário humano da sessão). `X-Actor` só vale no modo `stub` (testes); no `local` é ignorado, e com token de agente um valor diferente do slug dá 403. Cada rota exige uma ação de concessão (ver a tabela em [seguranca.md](../seguranca.md)).

**Concessões:** ainda não são aplicadas. Quando o Hil definir as regras, a checagem entra aqui.
