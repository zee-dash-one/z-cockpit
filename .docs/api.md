# API do z-cockpit

Estado: **v0.1, escrita liberada sem autenticação** (`COCKPIT_READONLY=0` em `/etc/z-cockpit/cockpit.env`). Decisão do Hil (01/12/2026): deixar tudo permitido até o sistema funcionar; depois a trava volta, só para o usuário `zcockpit`. O padrão do código continua `COCKPIT_READONLY=1`.

- Serviço: `uvicorn server.app:app` em `127.0.0.1:9090` (unidade `z-cockpit.service`, usuário `zcockpit`).
- Acesso externo: `https://<COCKPIT_HOST>/cockpit/api/…` pelo nginx, só de `COCKPIT_LAN_CIDR`, loopback e `COCKPIT_TAILNET_CIDR`.
- Documentação interativa local: `http://127.0.0.1:9090/docs` (OpenAPI gerado pelo FastAPI).
- Tudo em JSON. Datas em UTC, ISO 8601.

## Autenticação

Implementada (ver [seguranca.md](seguranca.md)). Toda escrita exige um principal autenticado:

- **Agente:** `Authorization: Bearer zc_...` (token mostrado uma vez em `POST /api/agents`). O autor é o slug do token; `X-Actor` diferente dele dá 403.
- **Humano (`COCKPIT_AUTH_MODE=local`):** `POST /api/auth/login` define o cookie `zc_session` (HttpOnly, Secure, SameSite=Strict, `Path=/cockpit/`, 12h deslizante, 7 dias no máximo). Escrita com cookie exige `Origin` (ou `Referer`) do mesmo host.
- **Leituras:** abertas por padrão (`COCKPIT_AUTH_READS=open`); com `required`, todo GET exige sessão ou Bearer (menos `/api/health`).

Códigos: **401** sem credencial válida (ou token revogado/adulterado); **403** autenticado sem permissão (a mensagem diz a ação e o escopo que faltam), ação só do humano feita por agente, `X-Actor` que não confere com o token, ou origem recusada (CSRF); **429** login bloqueado (5 falhas por usuário ou IP em 15 min).

### `POST /api/auth/login`

Corpo exato: `{"username": "...", "password": "..."}` (campo extra ou tipo errado: 422/400, sem eco da senha). Resposta: `{"principal": {...}, "mode": "local"}` e `Set-Cookie`. Erro de credencial é sempre 401 com a mesma mensagem.

### `POST /api/auth/logout`

Revoga a sessão do cookie e limpa o cookie. Idempotente (200 mesmo sem sessão).

### `GET /api/auth/me`

`{"principal": {"kind": "human|agent", "id", "display", "via", "is_owner"}, "mode": "..."}` ou 401. Aceita cookie ou Bearer.

## Endpoints disponíveis

### `GET /api/health`

Estado do próprio serviço.

```json
{ "ok": true, "db": "ok", "readonly": true, "sampled_at": "2026-12-01T23:17:02Z" }
```

### `GET /api/today`

Projetos ativos, contagem do parking lot e avisos.

- `active`: lista de projetos ativos (formato do projeto, abaixo).
- `parking_lot_count`: quantos projetos estão no parking lot (sem contar arquivados).
- `warnings`: textos de aviso. Hoje: mais de 3 ativos, e ativos sem próxima ação.
- `secret_alerts`: segredos críticos (obrigatórios, ou `secret` de prod) ausentes no cofre ou com rotação vencida: `[{project, env, key, reason, href}]` (fase 3 do zvault; ver [cofre.md](cofre.md)).
- `load`: carga cognitiva, `{value, total, parts, active, pending_approvals, open_incidents, active_without_next}`; `total` (= `value`) é a soma das quatro parcelas e `parts` as traz como `{ativos, aprovacoes, incidentes, sem_proxima_acao}`. `aprovacoes` = jobs `requested` + tarefas em `proposta`; `incidentes` = `events` com `kind=incident` e `resolved_at` vazio. Os campos planos antigos continuam.

### `GET /api/projects?include_archived=false`

Todos os projetos. Arquivados ficam de fora, a menos que `include_archived=true`.

```json
{ "sampled_at": "…", "projects": [ { "slug": "z-cockpit", "...": "..." } ] }
```

**Formato do projeto:**

| Campo | Tipo | Significado |
| --- | --- | --- |
| `id` | inteiro | identificador interno |
| `slug` | texto | nome da pasta em `/data/git/z-one` (chave das rotas) |
| `name` | texto | nome exibido |
| `category` | texto | `saas`, `game`, `bot`, `infra`, `devocional` ou `outro` |
| `stage` | texto | `ideia`, `prototipo`, `mvp`, `beta`, `producao`, `manutencao` ou `arquivado` |
| `is_active` | booleano | conta na regra dos 3 |
| `parking_lot` | booleano | fora da regra dos 3, visível |
| `next_action` | texto ou nulo | próxima ação |
| `next_action_at` | data ou nulo | quando a próxima ação foi definida |
| `review_at` | data ou nulo | próxima revisão |
| `created_at`, `updated_at` | data | registros de criação e alteração |
| `rag` | texto | `red`, `yellow` ou `green`: o pior entre Operação e Momentum (ver `rag_detail`) |
| `rag_detail` | objeto | `level`, `reason` (qual eixo puxou), `unknown` (sinais sem dado), `operation` e `momentum`, cada um com `level` (`green`, `yellow`, `red` ou `unknown`) e `signals` (`level`, `value`, `reason` por sinal) |

### `GET /api/settings/today_layout`

Layout escolhido para a tela Hoje.

```json
{ "layout": "cards", "default": true }
```

`layout` é `cards`, `list` ou `stage`. `default: true` quando o Hil ainda não escolheu.

## Tarefas

Tarefas de **servidor** (`scope=servidor`) são genéricas, sem projeto, com código `S-01`, `S-02`… Tarefas de **projeto** (`scope=projeto`) ficam dentro de um projeto, com código `01`, `02`… Ver [glossario.md](glossario.md).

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

Altera `title`, `body`, `status`, `priority`, `depends_on` ou `assigned_to`. Campos desconhecidos geram **422**; corpo vazio gera **400**.

- `assigned_to`: slug do responsável; `""` ou `null` limpa. O slug precisa estar em `jobs_core.AGENTS` (`claude`, `codex`, `gemini`, `opencode`, `agy`) ou ser de um agente ativo (não revogado); senão **422** `agente desconhecido`. Mudar `assigned_to` conta como `editar`: agente sem `editar` no escopo recebe **403**, inclusive para atribuir a si mesmo. Atribuir não executa nada. Gera evento `update` com `detail.assigned_to = [antes, depois]` e `message` ("atribuída a X" ou "sem responsável").
- Mudar para `feita` grava `completed_at`. Reabrir limpa o campo.
- Cada alteração gera um evento de auditoria (`create`, `propose`, `approve`, `update`, `complete`, `discard`).

### `POST /api/tasks/{id}/approve` (escrita)

Transforma uma proposta em tarefa `aberta`. Outros status geram **409**.

### `POST /api/tasks/{id}/dispatch` (escrita, só o humano `hil`)

Despacha a tarefa para um agente: cria um job `run_agent` que **nasce `requested`** e só roda depois de
`POST /api/jobs/{id}/approve`, **salvo** quando o agente tem permissão de execução vigente
(ver [Permissão de execução por agente](#permissão-de-execução-por-agente-tarefa-40)): aí o job nasce `approved`,
com `approved_by = "permissão:<agente>"`. Corpo **exatamente** `{"agent": "claude|codex|gemini|opencode|agy", "tier": "light|heavy"}`;
qualquer outro campo (`prompt`, `cwd`, `project`…) ou tipo errado dá **422**.

- O servidor monta o prompt a partir de um texto fixo (`api_tasks.DISPATCH_PROMPT`) com a ref da tarefa, o título
  (redigido, sem quebras de linha, até 200), o slug e a pasta `<COCKPIT_REPOS_BASE>/<slug>`. O corpo da tarefa não entra:
  o agente lê pela API de contexto. Tarefa de servidor usa o contexto `?project=z-cockpit` e roda sem pasta de trabalho.
- Payload gravado: `{agent, tier, prompt, project, task_id, cwd_project}` (`cwd_project = slug`; tarefa de servidor: sem
  `cwd_project` e `project = null`). `summary` = `Tarefa <ref> → <agente>`, `requested_by` = `hil`.
- Se a tarefa não tem responsável, `assigned_to` vira o agente. Gera evento `update` com `message`, `job_id` e,
  quando houver, `assigned_to = [null, agente]`.
- Resposta 201: `{"task": {...}, "job": {...}, "approval": {"approved", "approved_by", "grant_id", "reason"}}`.
  `reason` diz por que o job espera o Hil (ex.: `sem permissão vigente`, `tier heavy fora da permissão`,
  `limite diário atingido (3/3)`) ou `dentro da permissão`. O evento da tarefa leva `approved_by`, `grant_id` e
  `auto_approval`.
- Erros: 403 token de agente ou outro usuário; 404 tarefa inexistente; 409 tarefa `proposta`, `feita` ou `descartada`
  (só `aberta` e `em_andamento`), ou código/slug fora do padrão; 422 corpo inválido; 429 fila de aprovação cheia.

**Autor:** é o principal autenticado (slug do token do agente, ou o usuário humano da sessão). `X-Actor` só vale no modo `stub` (testes); no `local` é ignorado, e com token de agente um valor diferente do slug dá 403. Cada rota exige uma ação de concessão (ver a tabela em [seguranca.md](seguranca.md)).

**Concessões:** ainda não são aplicadas. Quando o Hil definir as regras, a checagem entra aqui.

## Memória de mudanças

Depois de merge na `main`, push relevante, homologação ou produção, o agente registra a mudança. Os 30 registros mais recentes ficam completos; acima disso, quem concluiu a tarefa escreve um resumo dos mais antigos.

### `GET /api/projects/{slug}/changes?limit=30`

Devolve `full_count`, `full_limit` (30), `needs_summary`, `summaries` (mais novo primeiro) e `changes` (registros completos, mais novo primeiro).

### `POST /api/projects/{slug}/changes` (escrita)

```json
{ "env": "prod", "kind": "deploy", "ref": "abc123", "what_changed": "…", "why": "…",
  "files": ["server/app.py"], "verification": "…", "pending": "…" }
```

- `env`: `repo`, `homol` ou `prod`. `kind`: `merge`, `push`, `deploy` ou `outro`.
- `occurred_at`: opcional (padrão: agora, UTC). `files`: lista ou texto separado por vírgula.
- Resposta **201** com o registro, `full_count` e `needs_summary`. Com `needs_summary: true`, o agente deve resumir.

### `POST /api/projects/{slug}/changes/summaries` (escrita)

Corpo: `{ "body": "resumo…" }`. Resume todos os registros completos fora dos 30 mais recentes e guarda o período e a quantidade cobertos. **409** se não houver o que resumir.

## PRDs e especificações

O conteúdo de uma versão não muda: mudar o texto é criar uma nova versão. Só uma versão vigente por projeto e tipo.

### `GET /api/projects/{slug}/docs?kind=&status=`

Lista as versões, sem o corpo.

### `GET /api/projects/{slug}/docs/{id}`

Uma versão, com o corpo em markdown.

### `POST /api/projects/{slug}/docs` (escrita)

Corpo: `{ "kind": "prd" | "spec", "title": "…", "body": "…", "status": "rascunho" | "vigente" }`. A versão é numerada automaticamente. Criar como `vigente` marca a vigente anterior como `substituido`, com `superseded_by` apontando para a nova.

### `PATCH /api/projects/{slug}/docs/{id}` (escrita)

Corpo: `{ "status": "vigente" | "substituido" }`. Só a versão vigente pode ser marcada como substituída (senão **409**).

## Segredos (cofre zvault, fase 3)

Só metadados; nenhum valor é guardado no banco. Desenho em [cofre.md](cofre.md).

`GET /api/infra` → `cofre`: `{state, level, vault, reason, observed_at, age_s, counts{total, present, missing_required, overdue, near_due}, attention[até 10: project, env, key, level, reason]}` (antes era "não monitorado").

### `GET /api/projects/{slug}/secrets`

`{ sampled_at, project, vault, signal, items, access, can_reveal, reveal_refusal, clipboard_ttl_s }`, com `Cache-Control: no-store`. `vault`: estado do cofre (`state` da observação e `vault`: `open|locked|not_configured|error|unknown`). Cada item: `id, env, key, ref, sensitivity, required, present, rotate_days, last_rotated_at, last_used_at, last_seen_at, rotation {pct, due_at, days_left, overdue}, level, reason, critical, reveal ("yes"|"confirm"|"cli")` e, em prod, `cli` com o comando `zvault get`. `access`: os 20 acessos mais recentes (`ts, actor, action, result, env, key`).

### `POST /api/projects/{slug}/secrets/{id}/reveal` (só o humano `hil`, sessão `local`)

Corpo opcional `{ "confirm": "<CHAVE>" }` (obrigatório em `homol`). Responde `{ env, key, value, clipboard_ttl_s }` com `no-store`. **403** em `prod` (detalhe com `zvault get <slug> prod <CHAVE>`), no modo `stub`, para agente, outro humano ou sessão emprestada; **409** sem confirmação em homol ou chave ausente no cofre; **423** cofre trancado; **503** broker ou token indisponível; **404** segredo de outro projeto ou chave sumida. Todo resultado (menos o 409 de confirmação) grava `secret_access`. Não existe rota de rotação: rotação é `zvault rotate` no terminal.

## Coleta

Os coletores rodam fora da API (`python -m server.collect`, pelo `z-cockpit-collect.timer`). A API só pede e mostra.

### `POST /api/sync` (escrita)

Corpo opcional: `{ "collector": "all" | "git" | "http" | "tls" | "docker" | "todo" | "adr" | "quotas" | "backups" | "notificacoes" | "infra" | "knowledge" | "rede" | "trafego" | "vault" | "ninerouter" }` (padrão `all`). **Só grava uma linha em `collect_requests`; não executa nada.** Responde **202** com `{ "id", "collector", "state": "requested", "deduped" }`. Se já existe um pedido igual em `requested`, devolve o id dele com `deduped: true` (a tela não enche a fila). Nome fora da lista ou campo extra geram **422**. Exige qualquer principal autenticado. O timer reivindica o pedido (`requested`, `running`, depois `done` ou `failed` com o erro) no próximo ciclo; pedido `running` há mais de 15 min é marcado `failed`.

### `GET /api/collect/status`

```json
{ "sampled_at": "…", "pending_requests": 1, "oldest_pending_age_s": 42,
  "collectors": [ { "name": "git", "state": "ok", "interval_s": 300, "age_s": 61,
                    "last_ok_at": "…", "last_run_at": "…", "items": 18, "error": null } ] }
```

`state`: `ok` (última execução ok dentro de 3x o intervalo), `stale` (sem execução ok há mais de 3x o intervalo; `age_s` mostra a idade), `failed` (a última execução falhou ou o recurso está `unavailable`; `error` diz por quê) e `unknown` (nunca rodou). Só `ok` vale como dado; os demais viram `unknown` no RAG e nunca aparecem como verde. Em execução ok, `error` carrega os avisos (por exemplo URL recusada).

### Regras do RAG (resumo; completas em [visoes.md](visoes.md))

- Uptime: vermelho só com 3 falhas seguidas em um link de produção; 1 ou 2 falhas, amarelo.
- Commit: verde <7 dias, amarelo 7 a 14, vermelho >14. Certificado: >14 verde, 7 a 14 amarelo, <7 vermelho. Backup (serviço com o nome do projeto): <3 dias verde, 3 a 7 amarelo, >7 vermelho. Cota: <70% verde, 70 a 90% amarelo, >90% vermelho; a cota é do servidor e entra na Operação dos projetos ativos.
- Sinal sem dado é `unknown`: não piora o RAG para vermelho, aparece em `rag_detail.reason` ("sem dado: ...") e Operação sem nenhum sinal conhecido é `unknown`, não verde.
- Próxima ação definida: verde; vazia em projeto ativo: vermelho; vazia nos demais: amarelo.

## Contexto do agente

### `GET /api/agent/context?project=<slug>`

A chamada que o agente faz antes de editar um projeto. Aceita `Authorization: Bearer zc_...` (mostra as permissões daquele agente) ou a sessão humana.

| Campo | Conteúdo |
| --- | --- |
| `project` | slug, nome, categoria, estágio, ativo, geladeira, próxima ação, revisão, sinal |
| `access` | caminho local, remote (sem credenciais), branch de referência, se é git |
| `tasks` | tarefas abertas do projeto e do servidor (`proposta`, `aberta`, `em_andamento`), cada uma com `assigned_to` |
| `assigned_to_me` | só com token de agente: tarefas abertas atribuídas ao slug do token, do projeto pedido e do servidor. Sem token a chave não existe |
| `decisions` | decisões (ADR) do projeto |
| `docs` | versões vigentes de PRD e especificação, sem o corpo |
| `memory` | último resumo, 10 registros recentes, `full_count`, `needs_summary` |
| `server_health` | resumo real dos coletores: `state` (`ok`, `degraded` ou `unknown`), `collectors` (estado e idade), `problems`, `never_ran`, pior `quota`, último `backup`, `cert` mais próximo, `docker` e `notifications` |
| `permissions` | ações do autor (`criar`, `concluir`, `editar`) no projeto e no servidor, a partir das concessões do principal autenticado; `enforced: true` (as rotas de escrita aplicam as mesmas regras). Sem credencial, tudo `false` e `actor: null` |
| `rules` | as regras de trabalho com o cockpit |

Permissões: `hil` tem todas. Um agente cadastrado tem as ações das concessões ativas (por projeto, para todos os projetos, ou de servidor). Um autor desconhecido não tem nenhuma. As rotas de escrita ainda não aplicam essas permissões.

## Agentes e concessões

Toda permissão é do Hil primeiro. Agentes recebem e perdem concessão. Revogar nunca apaga: grava `revoked_at`, e o histórico fica.

### `GET /api/agents?include_revoked=false` · `GET /api/agents/{slug}`

Agentes com as concessões ativas. Nunca devolve token nem hash.

### `POST /api/agents` (escrita)

Só o humano `hil`. Corpo: `{ "slug": "codex", "name": "Codex CLI", "ssh_key_ref": "id_ed25519_codex_zserver01", "default_grants": "all" }`. `default_grants`: `"all"` (padrão, decisão do Hil: concessão projetos-todos e servidor com criar, concluir e editar) ou `"none"`; **o padrão vai mudar**. O `slug` é o autor do agente; `hil` é reservado. Resposta **201** com o agente e o **token, mostrado só nesta resposta** (começa com `zc_`). O banco guarda apenas o sha256. **409** se o slug existe.

### `PATCH /api/agents/{slug}` · `POST /api/agents/{slug}/token` · `DELETE /api/agents/{slug}` (escrita)

Muda nome ou chave; troca o token (o anterior deixa de valer e o novo aparece só na resposta); revoga o agente e todas as concessões dele.

### `GET /api/grants?agent=&project=&include_revoked=false`

Concessões, com agente, escopo, projeto, ações, quem concedeu e quando.

### `POST /api/grants` (escrita)

```json
{ "agent": "codex", "scope": "projetos", "project": "z-cockpit", "actions": ["concluir", "editar"] }
```

- `scope`: `projetos` (com `project`, ou sem ele para todos os projetos) ou `servidor` (sem `project`).
- `actions`: subconjunto de `criar`, `concluir`, `editar`. Sem `criar`, o agente só propõe tarefas.
- **409** se já há concessão ativa para o mesmo agente, escopo e projeto (use `PATCH`).

### `PATCH /api/grants/{id}` · `DELETE /api/grants/{id}` (escrita)

Troca as ações (`{ "actions": [...] }`) ou revoga a concessão.

As permissões aparecem em `GET /api/agent/context`. As rotas de escrita ainda não as aplicam (decisão do Hil: travar depois).

## Permissão de execução por agente (tarefa 40)

Tabela `agent_run_grants` (separada de `agent_grants`, que é a concessão de escrita de tarefas). Uma permissão
ativa por agente da lista de execução (`claude`, `codex`, `gemini`, `opencode`, `agy`); outro slug dá **404**.
Padrão de agente sem permissão: **não roda sozinho** (todo job espera o Hil).

### `GET /api/agents/{agent}/run-grant?history=true`

`{"agent", "grant": {...} | null, "default", "used_today", "history": [...]}`. `grant` traz `id`, `auto_run`,
`tiers`, `repos`, `daily_limit`, `expires_at`, `allow_sensitive`, `granted_by`, `granted_at`, `revoked_at`,
`revoked_by`. `used_today` = jobs pré-aprovados do agente desde 00:00 UTC. Leitura segue `COCKPIT_AUTH_READS`.

### `PUT /api/agents/{agent}/run-grant` (escrita, só o humano `hil` com sessão `local` própria)

```json
{ "auto_run": true, "tiers": ["light"], "repos": ["z-cockpit"], "daily_limit": 5,
  "expires_at": "2026-12-31T23:59:00Z", "allow_sensitive": false }
```

- Todos os campos são **obrigatórios e explícitos**, menos `allow_sensitive` (padrão `false`). `null` = sem limite:
  `tiers` null = qualquer tier; `repos` null = qualquer projeto sob `COCKPIT_REPOS_BASE` (e tarefas de servidor);
  `daily_limit` null = sem limite por dia; `expires_at` null = até revogar. Liberdade total = tudo `null`.
- Lista vazia não vale (use `null`); `daily_limit` ≥ 1 (para bloquear, `auto_run: false`); `expires_at` ISO 8601
  **com fuso** e no futuro (gravado em UTC); `repos` precisa ser slug válido de projeto existente.
- Trocar = revoga a permissão ativa (rejeitando jobs pré-aprovados ainda não iniciados) e grava outra; o
  histórico fica. Gera evento com o resumo da permissão.
- Erros: **401** sem sessão; **403** token de agente, outro usuário, modo `stub` ou sessão emprestada
  (`grant-session`); **404** agente fora da lista; **413** corpo acima de 16 KB; **422** campo extra, campo
  faltando, tipo errado ou JSON inválido, com `detail = [{"field", "message"}]` em português.

### `DELETE /api/agents/{agent}/run-grant` (escrita, mesmas regras)

Revoga com efeito imediato: os jobs `approved` por essa permissão que ainda não começaram viram `rejected`
(resposta traz `jobs_rejected`). Sem permissão vigente: **404**. `DELETE /api/agents/{slug}` (revogar o agente)
também revoga a permissão de execução.

### Avaliação (na criação do job de despacho)

Na mesma transação `BEGIN IMMEDIATE` do INSERT (o limite diário não estoura com pedidos simultâneos). O job nasce
`approved` só se **tudo** vale: permissão ativa com `auto_run`, não vencida; agente não revogado em `agents`;
tier na lista (ou `null`); projeto na lista (ou `null`; tarefa de servidor só com `repos` null); pasta
`<base>/<slug>` existe e fica dentro da base; tarefa não sensível (título, corpo ou slug com segurança, security,
deploy, cofre, vault, segredo, secret, senha, password, token, credencial), salvo `allow_sensitive`; uso do dia
abaixo de `daily_limit`. Qualquer falha: `requested`, esperando o Hil. O runner revalida o `cwd` ao executar.

## Rotinas, regras de execução e eventos (plano 09, fase 1)

Desenho em [agendamento.md](agendamento.md). Rotina = tudo que roda sem o Hil clicar. Ela **nunca executa**: o
relógio (`python -m server.routines --tick`, timer `z-cockpit-tick` de 1 min) avalia o portão e cria jobs pelo
caminho de sempre (permissão do agente, aprovação, runner). Nenhuma rota executa nada.

**Leitura** (segue `COCKPIT_AUTH_READS`, como as outras leituras; agentes leem as rotinas e os eventos):

| Rota | Devolve |
| --- | --- |
| `GET /api/routines?owner=` | `{"routines": [...]}`: `id`, `name`, `description`, `owner`, `trigger {kind, expr, timezone}`, `action {kind, params, implemented}`, `enabled`, `paused_at`, `paused_by`, `paused_reason`, `fail_streak`, `next_due_at`, `last_due_at`, `max_retries`, `retry_delays_min`, `heartbeat_timeout_min`, `rules` (regras próprias), `last_run_at` e `last_state` (último disparo), `used_today` (disparos que contaram no limite do dia, no fuso da rotina) |
| `GET /api/routines/{id}` | uma rotina (apagada: 404) |
| `GET /api/routines/{id}/runs?limit=50` · `GET /api/routines/runs?routine_id=&state=&limit=` | disparos: `scheduled_for`, `attempt`, `state` (`processando`, `pendente`, `aguardando`, `concluido`, `falhou`, `pulado`, `so_aviso`, `cancelado`), `decision` (`passou`, `fila`, `pulou`, `so_avisar`), `reason`, `failure_kind`, `job_id`, `not_before`, `result` |
| `GET /api/routines/catalog` | vocabulário fechado: ações (com `implemented`, `idempotent` e o schema dos parâmetros), gatilhos, tipos de regra, tipos de evento |
| `GET /api/routines/settings` | padrões globais: `max_agent_jobs` (1), `max_script_jobs` (2), `heartbeat_timeout_min` (30), `max_retries` (3), `retry_delays_min` ([1, 5, 30]), `max_fires_per_tick` (10) |
| `GET /api/gate-rules?routine_id=&scope=global` | regras: `id`, `routine_id` (null = global), `kind`, `params`, `enabled`, `description` |
| `GET /api/pipeline-events?routine_id=&kind=&agent=&job_id=&severity=&since_id=&before_id=&limit=100` (também `GET /api/routines/pipeline-events`) | eventos, o mais novo primeiro: `ts`, `kind`, `severity` (`info`, `aviso`, `critico`), `message` (português), `routine_id`, `run_id`, `job_id`, `agent`, `detail` (redigido). Paginação: `next_before_id` (id do último da página, ou `null` se a página veio incompleta) vai em `before_id` |
| `GET /api/routines/status` | relógio e concorrência: `last_tick_at` (último tick bem-sucedido, `engine_state.tick_last_at`; `null` = nunca rodou), `tick_age_s`, `stalled` (idade acima de `stall_after_min`, padrão 5), `running_agent_jobs`, `running_script_jobs`, `limits {max_agent_jobs, max_script_jobs}` |

**Escrita**: só o humano `hil` com sessão `local` própria (mesma regra de `run-grant`). **401** sem sessão; **403**
token de agente, outro usuário, modo `stub`, sessão emprestada ou `Origin` de outro host. Corpo estrito (campo
extra, tipo errado ou faltando: **422** com `detail = [{"field", "message"}]` em português), até 16 KB (**413**).

### `POST /api/routines` (201)

```json
{ "name": "despachar-tarefas", "description": "pega tarefas prontas", "owner": "servidor",
  "trigger": {"kind": "cron", "expr": "*/10 * * * *", "timezone": "America/Sao_Paulo"},
  "action": {"kind": "despachar_tarefas", "params": {"max_jobs": 5}},
  "enabled": true, "max_retries": null, "retry_delays_min": null, "heartbeat_timeout_min": null }
```

- `name`: `[a-z0-9][a-z0-9_-]{1,59}`, único entre as rotinas não apagadas (**409** se repetido). `owner`: `servidor`
  ou agente da lista de execução.
- `trigger.kind`: `cron` (5 campos, só dígitos e `* , - /`, até 100 caracteres, sem nomes nem `@daily`; expressão
  que nunca dispara é recusada) ou `intervalo` (minutos, 1 a 10080, só dígitos). `evento` é modelado e ainda
  recusado. `timezone`: nome IANA (padrão `America/Sao_Paulo`); o cron e o limite do dia usam esse fuso.
- `action.kind`: vocabulário fechado. Implementadas: `despachar_tarefas` (`params: {"max_jobs": 1..50}`,
  padrão 5) e `resumo_diario` (`params: {}`; script fixo, sem agente: ver Alertas). `rodar_agente`, `script_zcron` e `coletor` são modeladas (parâmetros validados) e recusadas com
  "ainda não implementada". Nunca há comando em texto livre.
- `max_retries` (0 a 3), `retry_delays_min` (1 a 3 esperas de 1 a 1440 min), `heartbeat_timeout_min` (1 a 1440):
  `null` = padrão global.

### `PATCH /api/routines/{id}`

Campos aceitos: `description`, `trigger`, `action_params` (da mesma ação), `enabled`, `max_retries`,
`retry_delays_min`, `heartbeat_timeout_min`. `name`, `owner`, o tipo da ação e os campos de estado (`paused_at`,
`fail_streak`, `next_due_at`) não são editáveis (**422**). Trocar o gatilho recalcula o próximo disparo.

### `POST /api/routines/{id}/pause` · `POST /api/routines/{id}/resume` · `DELETE /api/routines/{id}`

Pausar não cancela jobs já criados. Retomar (inclusive a rotina pausada pelo portão por falhas seguidas) zera
`fail_streak`, cancela tentativas pendentes e recalcula o próximo disparo; só o hil retoma. Apagar é soft delete:
o nome fica livre, as regras da rotina saem, os disparos e os eventos ficam.

### `PUT /api/gate-rules` · `DELETE /api/gate-rules/{id}`

```json
{ "routine_id": 12, "kind": "limite_dia", "params": {"max": 3}, "enabled": true }
```

`routine_id` obrigatório e explícito (`null` = regra global). Uma regra por tipo e escopo: o `PUT` cria ou
substitui. A regra da rotina vence a global do mesmo tipo; regra desligada é ignorada. Tipos e parâmetros:

| Tipo | Parâmetros (todos obrigatórios; `null` onde indicado) | Efeito |
| --- | --- | --- |
| `janela` | `inicio`, `fim` (`HH:MM`), `dias` (lista de `dom seg ter qua qui sex sab` ou `null` = todos), `fuso` (IANA) | fora: `pulou`. `fim < inicio` atravessa a meia-noite (a parte da madrugada pertence ao dia de início) |
| `uma_por_vez` | nenhum | `pulou` se a rotina tem disparo aberto ou job `requested/approved/running` criado por ela |
| `limite_dia` | `max` (inteiro 1..10000 ou `null` = sem limite) | `pulou` ao atingir; conta disparos e tentativas que passaram no dia do fuso da rotina |
| `aprovacao` | `modo`: `automatica_por_permissao` (padrão) ou `sempre_humana` | `sempre_humana`: decisão `fila`, o job nasce `requested` |
| `recursos` | `carga_max` (por CPU), `memoria_livre_min_mb`, `disco_livre_min_pct` (cada um ou `null`; ao menos um) | `pulou` com o valor lido; leitura falhou = `pulou` |
| `pausa_por_falha` | `falhas` (1..100 ou `null` = nunca) | N falhas finais seguidas pausam a rotina; sem regra = 3 |
| `sensivel` | `modo`: `bloquear` ou `pedir_aprovacao` | vale para a rotina (nome/descrição) e, no despacho, para cada tarefa |
| `so_avisar` | `severidade` opcional: `info`, `aviso` (padrão) ou `critico` (`{}` antigo vale `aviso`) | nunca cria job: grava `gate.skipped` e `routine.notice` (com a severidade) e abre o alerta `rotina.aviso` |

### `PUT /api/routines/settings`

Corpo com as seis chaves de `GET /api/routines/settings`, todas obrigatórias. `max_agent_jobs` 1..8,
`max_script_jobs` 1..16, `heartbeat_timeout_min` 1..1440, `max_retries` 0..3, `retry_delays_min` com uma espera
por nova tentativa, `max_fires_per_tick` 1..100.

### Eventos (`pipeline_events`)

Só leitura pela API; não há rota de escrita, edição ou remoção. Tipos: `routine.created|updated|paused|resumed|
deleted|due|notice`, `rule.set|deleted`, `settings.updated`, `gate.passed|queued|skipped`, `job.created`,
`run.started|succeeded|failed|timeout|retry_scheduled|cancelled`, `dispatch.agent_paused`, `tick.slow` e, da fase 2,
`alert.raised|resolved|reminded|acknowledged|dismissed`, `channel.set|test`, `notify_rule.set|deleted`,
`alert_settings.updated`, `delivery.failed` (o motor de alertas grava estes e nunca os consome) e `seed.examples`
(comando de operador `python -m server.routines_cli`, ver [agendamento.md](agendamento.md)). `run.failed` traz
`detail.nova_tentativa` (true = ainda vai repetir; o alerta só abre na falha final). Retenção: 90 dias.

## Alertas, canais, entregas e regras de aviso (plano 09, fase 2)

Desenho em [agendamento/fase2.md](agendamento/fase2.md). O alerta nasce de um **detector**
(dentro do tick, sem rede) por **transição**; a entrega para fora é do passo `python -m server.notify --deliver`.

**Leitura** (segue `COCKPIT_AUTH_READS`; agentes leem):

| Rota | Devolve |
| --- | --- |
| `GET /api/alerts?state=&severity=&kind=&include_dismissed=false&before_id=&limit=100` | `alerts` (o mais novo primeiro; `state=vivos` = aberto + reconhecido; dispensados só com `include_dismissed=true`), `live_counts` (`"aberto:aviso": n`...), `clock` (o mesmo de `/api/routines/status`) |
| `GET /api/alerts/{id}` | alerta + `deliveries` |
| `GET /api/alerts/catalog` | `kinds` (título, `oneshot`, `resolve_on_ack`, canais padrão por severidade), `detectors` (nome, tipos, modo `evento`/`estado`, onde roda), `not_implemented` (com o motivo) |
| `GET /api/alerts/settings` | `effective` e `defaults` da configuração (abaixo) |
| `GET /api/alert-channels` | canais: `id`, `kind` (`sininho`, `telegram`, `email`), `name`, `enabled`, `config` (só campos não secretos), `secret_ref` (referência `z-vault://...`, nunca o segredo) |
| `GET /api/alert-deliveries?alert_id=&channel_id=&state=&limit=` | entregas: `state` (`pendente`, `enviada`, `falhou`, `pulada`), `round` (1 = aviso, 2.. = reavisos), `attempts`, `next_attempt_at`, `sent_at`, `error` (categoria fixa), `reason` (por que pulou ou foi adiada) |
| `GET /api/notify-rules` | regras de aviso |

Alerta: `id`, `fingerprint`, `source` (detector), `kind`, `title`, `severity` (`info`, `aviso`, `critico`), `state`
(`aberto`, `reconhecido`, `resolvido`), `summary` (português, curto, sem segredo), `detail`, `count`, `oneshot`
(evento único: nasce resolvido e é entregue), `first_at`, `last_at`, `resolved_at`, `resolved_reason`, `acked_at`,
`acked_by`, `dismissed_at`, `dismissed_by`, `last_notified_at`, `reminders`, `routine_id`, `job_id`, `project`, `agent`.

**Escrita**: todas só do humano `hil` com sessão `local` própria, **inclusive "Ciente" e dispensar** (agente,
outro humano, `stub` e sessão emprestada **403**; sem sessão **401**; `Origin` de outro host **403**). Corpo
estrito, até 16 KB (**413**), **422** com `detail = [{"field", "message"}]` em português.

| Rota | Faz |
| --- | --- |
| `POST /api/alerts/{id}/ack` | "Ciente": `aberto → reconhecido` (tipo `resolve_on_ack`, como segurança, vai a `resolvido`); para o reaviso e pula as entregas ainda pendentes. Já resolvido: **409** |
| `POST /api/alerts/{id}/dismiss` | some do sininho; entregas pendentes viram `pulada`. Se a condição continua, o alerta fica vivo e calado (não reabre a cada minuto) e resolve quando ela acaba. Apagado 90 dias depois |
| `POST /api/alert-channels` (201) | `{"kind": "telegram", "name": "meu-telegram", "config": {"chat_id": "-100123"}, "secret_ref": "z-vault://z-cockpit/prod/TELEGRAM_BOT_TOKEN"}` ou e-mail com `config {para, de, smtp_host, smtp_porta, smtp_usuario, tls: ssl|starttls}`. Nasce **desligado** (`enabled` no corpo: 422). Valor com cara de segredo em qualquer campo: 422 sem ecoar o valor |
| `PATCH /api/alert-channels/{id}` | `name`, `config`, `secret_ref`, `enabled`. Desligar pula as entregas pendentes do canal. O sininho não se edita (422) |
| `POST /api/alert-channels/{id}/test` (202) | enfileira uma mensagem de teste só para esse canal (mesmo desligado). A rota não abre rede: o envio é do passo de entrega |
| `POST /api/notify-rules` (201) · `PATCH /api/notify-rules/{id}` · `DELETE /api/notify-rules/{id}` | `{"name": "", "severity": null, "kind": "cota.*", "routine_id": null, "agent": null, "project": null, "channels": [1, 2], "enabled": true}`. `channels` obrigatório (`[]` = só histórico). `kind` exato do catálogo ou prefixo `x.*` |
| `PUT /api/alerts/settings` | uma ou mais chaves (cada uma inteira): ver tabela |

Regra de aviso: casam severidade, tipo, rotina, agente e projeto (`null` = qualquer); vence a mais específica
(empate: menor id). Sem regra que case, vale o padrão: `info` nenhum canal (histórico e resumo), `aviso` sininho,
`critico` sininho + Telegram; publicação em prod concluída e homol falhou: sininho + Telegram; resumo diário: os
canais de `resumo_diario.canais`. O conjunto de canais é fixado **quando o alerta abre**: o reaviso rearma só essas
entregas (sem escalada para outro canal).

| Chave de `alert_settings` | Padrão | O que é |
| --- | --- | --- |
| `reaviso` | `{"aviso": 24, "critico": 4, "por_tipo": {}}` | horas entre reavisos enquanto aberto (1..168 ou `null` = nunca); `por_tipo` vence a severidade. `info` nunca |
| `silencio_noturno` | `{"ligado": true, "inicio": "22:00", "fim": "06:00", "fuso": "America/Sao_Paulo", "canais": ["telegram"]}` | nesses canais, só `critico` sai; o resto é adiado para o fim do silêncio |
| `silencios` | `{"itens": []}` | `[{"tipo" OU "rotina_id", "ate"}]`: canais externos pulados até `ate`, **no máximo 24 h** a partir de agora (segurança; o banco adulterado com mais que isso é ignorado) |
| `resumo_diario` | `{"canais": ["sininho", "email"]}` | tipos de canal do resumo |
| `quota_alert_windows` | `{"padrao": ["weekly", "monthly"], "por_provedor": {"openrouter": ["daily"]}}` | janelas de cota que alertam, por provedor (1m e 30m nunca). A **faixa** é a régua do usuário (`/api/settings/thresholds`, sinal `quota`): não há faixa própria dos alertas (a chave `quota_faixa` saiu em 06/12/2026: enviar dá 422 "campo desconhecido"; linha antiga no banco é ignorada) |
| `quota_contas` | `{"provedores": {}}` | contas por provedor: `{"openrouter": {"unidade": "requests", "contas": [{"nome": "a", "limite": 1000}]}}`; a linha de `quotas` da conta é `openrouter-a:requests`. Quem grava as linhas é o coletor `ninerouter` (uma por conta **ativa** do 9router, nome em minúsculas, limite do cadastro ou 1000); conta ativa fora do cadastro também alerta, com o limite que o coletor gravou. Conta que deixa de estar ativa recebe uma linha "encerrada" (`used` e `lim` nulos), que `/api/infra` e `/api/agents/overview` omitem |
| `tarefas` | `{"alta_sem_responsavel_dias": 3, "em_andamento_parada_dias": 7, "bloqueada_parada_dias": 7}` | prazos de "tarefa em danger" |
| `prazos` | `{"aprovacao_horas": 4, "relogio_parado_min": 5, "login_falhas": 10, "login_janela_min": 15}` | job esperando aprovação, relógio parado, login em série |
| `entrega` | `{"max_tentativas": 3, "esperas_min": [1, 5, 30], "timeout_s": 10, "lote": 20, "link_base": null}` | envio; `link_base` (https, sem consulta) monta o link "abrir no cockpit" das mensagens |

Detectores e tipos acrescentados em 06/12/2026 (fechando as lacunas das fases 1 e 2):

| Tipo | Severidade | Abre quando | Resolve quando |
| --- | --- | --- | --- |
| `rotina.aviso` | a da regra `so_avisar` | rotina ativa com `so_avisar` efetiva cujo último disparo decidido foi `so_avisar` | a rotina é pausada, desligada ou apagada, a regra sai ou é desligada, ou o último disparo decidido não foi `so_avisar` (ex.: pulou pela janela) |
| `disco.enchendo` | aviso (amarelo) / critico (vermelho) | disco do último retrato do host (`infra_samples.disks_json`) na faixa `thresholds.disk` | volta abaixo do aviso (coletor `infra` sem dado ou disco `null`: mantém) |
| `git.main_a_frente_de_prod` | info (só histórico e resumo) | `git_state.main_commit` diferente do `deploys.commit_sha` do último deploy ok em prod | publicado (mesmo commit; curto x longo por prefixo). Sem commit de prod ou git parado: mantém |
| `deploy.sem_backup` | aviso | deploy novo em prod e o último backup do serviço de mesmo nome **até a hora do deploy** está vazio ou além do aviso de `thresholds.backup` | sinal de backup atual verde ou régua `backup` desligada. Projeto sem backup cadastrado não alerta |

O link das mensagens externas é `<link_base>#/notificacoes?alerta=<id>`: **só abre a tela**. Não há token na URL,
nenhum GET muda estado e o "Ciente" exige entrar no cockpit (sessão local do hil).

## Jobs e aprovações (tarefa 03; no ar depois do deploy)

Nenhuma rota executa comando. O runner (`python -m server.runner --once`, timer de 1 min) executa só jobs `approved`,
respeitando a concorrência global das rotinas (padrão: 1 `run_agent` e 2 scripts `running` ao mesmo tempo, e nunca
dois jobs do mesmo agente; o resto espera `approved`). Job criado por rotina guarda o disparo em `jobs.routine_run_id`.
`kind` fechado: `run_agent`, `deploy`, `restart_service`, `backup`. Estados: `requested → approved → running → done|failed`,
mais `rejected` e `expired` (requested há mais de 24h; aplicado na leitura e no runner).

### `POST /api/jobs` (produtor)

`Authorization: Bearer <token de produtor>` (arquivo `COCKPIT_PRODUCER_TOKEN_FILE`). Corpo
`{"kind", "payload", "summary"?}`, tudo com campos extras proibidos. Payload por kind:
`run_agent` = `{agent: claude|codex|gemini|opencode|agy, tier: light|heavy, prompt (1..4000, sem NUL), project?, task_id?, cwd_project?}`
(`task_id` precisa existir; `cwd_project` precisa ser igual a `project`; os dois só aparecem no payload quando enviados);
`deploy|restart_service|backup` = `{target}` com o alvo na allowlist do servidor (`COCKPIT_JOB_TARGETS_FILE`).
Respostas: 201 com o job; 401 token ausente/errado; 503 token não configurado (falha fechada); 422 kind/payload/projeto
inválido (a resposta nunca ecoa o payload); 413 corpo acima de 2 MB; 429 fila com 200 `requested`.
`requested_by` vira `producer` ou `producer:<X-Actor>` (token de produtor), ou `agent:<slug>` quando o token é de um agente com `criar` em `servidor` (sem a concessão: 403).

### `GET /api/job-templates` · `POST /api/jobs/from-template`

Modelos fixos do servidor (`server/job_templates.py`), com `available` (alvo na allowlist) e `needs_double_confirm`.
`from-template` aceita **somente** `{"template_id": "..."}`: qualquer outro campo ou formato dá **400**; modelo
desconhecido 404; modelo sem alvo na allowlist 422. O job criado fica `requested`.

### `GET /api/jobs?state=&limit=` · `GET /api/jobs/{id}`

`state` fora da lista dá 422. A leitura expira os jobs vencidos antes de responder. Nunca devolve `confirm_hash`.

### `POST /api/jobs/{id}/approve` · `POST /api/jobs/{id}/reject` (escrita)

Só o humano `hil` autenticado (sessão); agente, outro usuário ou token de produtor dão 403/401. Transição atômica:
decidir de novo, aprovar rejeitado ou expirado dá **409**. `deploy` e `restart_service`: o 1º approve devolve
**428** com `confirm_token` (uso único, 5 min, guardado só como sha256); o 2º approve manda
`{"confirm_token": "..."}`. Token errado, de outro job, usado ou vencido dá 403; pedir de novo gera outro e invalida o anterior.

## Agentes: execuções e visão geral

Estas rotas são registradas **antes** de `/api/agents/{slug}`, por isso `runs` e `overview` não viram slug
(e esses slugs são reservados no cadastro de agentes).

### `GET /api/agents/runs?agent=&status=&limit=`

`agent_runs` mais recentes primeiro (`limit` 1..200, padrão 50). `quota_before`/`quota_after` = tokens usados do agente
em `agent-control.sh status` (janela mais longa disponível), NULL se o script faltar ou vier malformado.

### `GET /api/agents/overview`

`recent_runs` (10), `failures_24h`, `queue` (`requested`, `approved`, `running`), `quota` (última linha por provider e janela)
e `"9router": "não monitorado"`.

## Escrita (geral)


Devolvem **403** quando `COCKPIT_READONLY=1` (padrão do código). Em produção hoje estão liberados.

### `PATCH /api/projects/{slug}`

Altera campos de um projeto. Campos aceitos: `next_action`, `next_action_at`, `stage`, `is_active`. Qualquer outro campo gera **422**. Sem campos, gera **400**.

- `is_active: true` tira o projeto do parking lot.
- Resposta: `{ "project": {…}, "warnings": [] }`. Ultrapassar 3 ativos gera aviso, mas não bloqueia.

### `PUT /api/settings/today_layout`

Corpo: `{ "layout": "cards" | "list" | "stage" }`. Qualquer outro valor gera **422**.

### `GET|PUT|DELETE /api/settings/thresholds`

Faixas de aviso e perigo dos sinais (régua única do RAG e da tela Infra). Sinais: `quota` (`warn_pct` 70, `danger_pct` 90), `commit` (`warn_days` 7, `danger_days` 14), `backup` (3 e 7 dias), `cert` (`warn_days_left` 14, `danger_days_left` 7; invertido), `uptime` (`warn_failures` 1, `danger_failures` 3), `deploy` (`warn_days_without` 7), `network` (`latency_warn_ms` 300, `latency_danger_ms` 2500, `warn_failures` 1, `danger_failures` 3, `stale_after_s` 300; ver [infra-rede.md](infra-rede.md)), `traffic` (`out_warn_mbps`, `out_danger_mbps`: opcionais, ausentes por padrão = sem faixa; Mbps), `database` (`warn_budget_pct` 80, `danger_budget_pct` 100, `wal_warn_mb` 64, `freelist_warn_pct` 25, `quick_check_small_days` 7, `quick_check_large_days` 30, `quick_check_large_mb` 200, `skip_check_above_mb` 2048; o grande precisa ser menor que o limite de pulo) `secrets_rotation` (80 e 100) e `disk` (`warn_pct` 80, `danger_pct` 90; uso do disco em %, 0 a 100, crescente). Todo sinal tem `enabled` (padrão `true`). A mesma régua vale para os alertas: `quota` (alerta `cota.agente`), `disk` (`disco.enchendo`) e `backup` (`backup.atrasado` e `deploy.sem_backup`).

- `GET` (aberto como as leituras): `{effective, defaults, overrides, units}`. Só o que difere do padrão é guardado.
- `PUT` (só o dono humano; agente e outro humano recebem 403, sem sessão 401): corpo parcial com merge sobre os overrides atuais, tudo ou nada. Corpo acima de 16 KB gera 413. Erro de validação gera **422** com `detail: [{field, message}]` em português: número não finito, fora da faixa plausível (pct 0 a 1000, dias 0 a 3650, falhas inteiras de 1 a 100), tipo errado, campo ou sinal desconhecido, unidade trocada (`unit` aceito só se igual à unidade fixa), aviso não antes do perigo (no cert, aviso não maior que o perigo; na rede, `latency_danger_ms` acima de 3000 e `stale_after_s` abaixo de 120).
- `DELETE` (só o dono humano): volta ao padrão de fábrica; sem override é um no-op sem evento.
- Toda mudança grava um evento `note` com quem mudou, o campo, o antes e o depois. Valor salvo corrompido gera aviso no log e cai no padrão de fábrica.

## Bancos SQLite (tarefa 06)

Ver [bancos.md](bancos.md). Nenhum handler abre banco de projeto, executa comando ou varre disco; o coletor `sqlite` (15 min) é um processo separado e só lê.

### `GET /api/databases`

`{sampled_at, count, worst_id, databases: [...]}`. Cada banco: `id`, `label`, `engine`, `scope`, `role`, `critical`, `budget_mb`, `path`, `project` (slug ou null), `monitored`, `level` (green|yellow|red|unknown), `reason`, `stats` (último `db_stats`: tamanhos, `total_bytes`, `budget_pct`, páginas, `freelist_count`, `journal_mode`, `schema_hash` truncado, `last_write_at`, `open_ms`, `ok`, `error`) e `quick_check` (`ts`, `ok`, `ms`, `msg`; `ok` null = "não verificado"). Motor que não é SQLite vem com `monitored=false` e `reason="não monitorado"`. Coletor `sqlite` stale ou nunca executado: `unknown`, nunca verde.

### `GET /api/databases/{id}`

O mesmo item, mais `history` (últimas 48 amostras, da mais antiga à mais nova) e `growth_24h` (`bytes`, `pct`, `span_s`; null se não há duas amostras boas num intervalo de 1 a 24 h). Inexistente: 404.

### `POST /api/databases` (escrita, só o dono humano) · `DELETE /api/databases/{id}` (idem)

Corpo do POST: `{path, engine="sqlite", label, project (slug), scope="local", role, critical=false, budget_mb}`; campo extra ou valor fora da lista: 422. Para `sqlite` o caminho precisa ser absoluto, sem NUL nem `..`, sem controle, arquivo regular (não FIFO, não symlink) com o cabeçalho `SQLite format 3\0` no momento do registro (arquivo vazio, texto, diretório: 422). Outros motores não têm caminho e exigem `label`. Duplicado (mesmo caminho normalizado): **409**; projeto inexistente: 404. O DELETE só remove do registro (cascata em `db_stats`); o arquivo não é tocado. Agente (mesmo com todas as concessões): 403; sem sessão: 401.

### `POST /api/databases/{id}/check` (escrita, 202)

Só grava `collect_requests` (`collector='sqlite'`, `database_id`). Deduplica pedido ainda `requested` do mesmo banco (`deduped: true`). Permissão: `editar` no projeto do banco; sem projeto, só o dono humano. Banco que não é SQLite: 422; inexistente: 404. O executor mede só esse banco, força o `quick_check` (salvo acima de `skip_check_above_mb`) e não conta como execução do coletor.

### Outros endpoints

`GET /api/infra` ganha `databases`: `{count, counts{green,yellow,red,unknown}, unmonitored, total_bytes, worst[5]}`. `GET /api/today` ganha `database_alerts` (banco crítico em vermelho) e uma linha em `warnings` por alerta. O RAG do projeto ganha o sinal `db.health` na Operação (o pior banco SQLite do projeto; o motivo cita o banco). `POST /api/sync` continua recusando `collector: "sqlite"`.

## Rede e InfraPulse (tarefa 15)

Ver [infra-rede.md](infra-rede.md) (desenho, estados e limites). Nenhum handler sonda, resolve nome, abre conexão ou executa comando: quem mede é o coletor `rede` (60 s), em processo separado. Escrita só do dono humano (agente com token, mesmo com todas as concessões: 403; sem sessão: 401; modo somente leitura: 403). Corpos com `extra="forbid"` e tipos estritos (`port: true` ou `"443"` dão 422).

### `GET /api/network`

```json
{"sampled_at": "2026-12-04T14:00:00Z", "enabled": true, "state": "ok", "level": "green",
 "reason": "2 componente(s) respondendo dentro das faixas", "observed_at": "2026-12-04T13:59:40Z", "age_s": 20,
 "stale": false, "count": 1, "max_targets": 20,
 "collector": {"state": "ok", "age_s": 20, "last_ok_at": "2026-12-04T13:59:40Z", "interval_s": 60},
 "tailscale": {"id": "tailscale", "kind": "tailscale", "label": "Tailscale", "enabled": true, "state": "ok",
   "level": "green", "reason": "Tailscale ativo, 12 de 27 peers online",
   "sample": {"ts": "...", "age_s": 20, "ok": true, "latency_ms": null, "error": null},
   "backend_state": "Running", "self_online": true, "hostname": "z-server-01", "peers_total": 27, "peers_online": 12},
 "targets": [{"id": 1, "kind": "tcp", "label": "Cloudflare", "host": "one.one.one.one", "port": 443, "enabled": true,
   "state": "ok", "level": "green", "reason": "respondeu",
   "sample": {"ts": "...", "age_s": 20, "ok": true, "latency_ms": 18, "error": null},
   "consecutive_failures": 0, "check_pending": false}]}
```

`state` é a qualidade da observação: `ok` (medição fresca), `unknown` (nunca medido), `stale` (mais velha que `stale_after_s`, coletor parado ou relógio voltou) e `failed` (coletor falhou ou retrato inválido). `level` é a saúde (`green|yellow|red|unknown`) e **só é verde com `state=ok`**. **Sem nenhuma sonda ligada o nível geral nunca é verde** (só Tailscale: `state=ok`, `level=unknown`, motivo "nenhuma sonda cadastrada; ..."; Tailscale amarelo/vermelho continua aparecendo). Alvo desligado vem com `enabled=false`, `reason="desligado"` e fica fora do nível geral. `observed_at` e `age_s` são os do componente **mais velho**. Rede desligada na régua: `state="na"`. Do Tailscale só saem `backend_state`, `self_online`, `hostname` do próprio nó e as contagens de peers: nunca IP, chave nem nome de peer.

### `POST /api/network/targets` (escrita, só o dono humano, 201)

Corpo: `{label (1-80), kind: "tcp"|"dns", host, port (inteiro 1-65535; obrigatório em tcp, proibido em dns), enabled=true}`. A validação é só de sintaxe (nenhum `getaddrinfo` no handler): nome RFC 1123 em ASCII ou IP literal; recusa `localhost`, `*.localhost`, loopback, link-local (inclui 169.254.169.254), não especificado, multicast, reservado, escopo `%`, credenciais, esquema, caminho, espaço/controle, último rótulo numérico/hex (`2130706433`, `0x7f000001`) e IP no tipo dns: **422**. Duplicado (tipo, host, porta): **409**; mais de 20 alvos: **409**; banco travado: **503**.

### `PATCH /api/network/targets/{id}` · `DELETE /api/network/targets/{id}` (escrita, só o dono humano)

PATCH aceita `label`, `host`, `port`, `enabled` (o tipo não muda; sem campo: 400). Trocar `host` ou `port` apaga as medições antigas do alvo. DELETE apaga o alvo e as medições dele. Inexistente: 404.

### `POST /api/network/targets/{id}/check` (escrita, 202)

Só grava `collect_requests` (`collector='rede'`, `net_target_id`); o timer executa e a medição aparece no `GET`. Deduplica pedido ainda `requested` (`deduped: true`). Alvo desligado: 422. O check de um alvo não conta como execução do coletor.

### `GET /api/infra/traffic?window=15m|1h|24h|7d` (tráfego de rede)

Leitura pública como as demais GET de infra; sem escrita. `window` fora da lista: 422 (padrão `15m`). Resposta:

```json
{"interfaces": [{"name": "enp2s0", "label": "Física (enp2s0)", "kind": "physical|tailscale|other",
  "points": [{"ts": "2026-12-04T14:00:05Z", "rx_bps": 1200.0, "tx_bps": 300.0}],
  "current": {"rx_bps": 1200.0, "tx_bps": 300.0, "age_s": 3}, "peak": {"rx_bps": 9000.0, "tx_bps": 800.0},
  "state": "ok|stale|unavailable|unknown",
  "band": {"level": "unknown|green|yellow|red", "reason": "sem faixa", "out_warn_mbps": null, "out_danger_mbps": null}}],
 "window": "15m", "sampled_at": "...", "interval_s": 5, "sampler": true}
```

- `rx_bps`/`tx_bps` são **bytes por segundo** (nome do contrato). Só números agregados: nenhum IP, peer ou destino.
- `15m` e `1h` vêm do anel em memória do amostrador (5 s, 720 pontos por interface); `24h` (1 ponto por minuto) e `7d` (1 ponto por 10 min) vêm de `net_traffic` (coletor `trafego`). `interval_s` é o espaçamento esperado dos pontos: o front quebra a linha quando o intervalo entre pontos passa de 3x isso (lacuna).
- Contador que diminui (reinício) ou intervalo anormal descarta o ponto; falha de leitura é ponto ausente e `state: "unavailable"`, nunca zero. `unknown`: amostrador não rodando ou sem leitura ainda (API recém-iniciada ou sem reiniciar após o deploy); `stale`: último ponto com mais de 15 s.
- `band`: faixa opcional do usuário (`traffic.out_warn_mbps`/`out_danger_mbps`, em Mbps, ausentes por padrão = `sem faixa`, neutro). Só a interface física é avaliada, só informa (não entra no Hoje nem no RAG).

`GET/PUT /api/settings/traffic_interfaces`: lista de interfaces (`{"interfaces": [...]}`; até 8 nomes `[a-z0-9_.-]{1,15}`, fora `lo`, `docker0`, `br-*`, `veth*`; 422 se inválida). Sem valor salvo vale o padrão (interface física com `/sys/class/net/<if>/device` e `tailscale0`); nomes que não existem no host são ignorados. PUT: só o dono humano. Chave `traffic_interfaces` em `ui_settings`. O coletor `trafego` aceita `POST /api/sync` com `collector: "trafego"`.

### `GET /api/infra/turbo` (Turbo Watcher, 200 ms sob demanda)

Leitura pública como as demais `GET /api/infra/*`; sem escrita, sem banco. `?since=<ts em ms>` (opcional, exclusivo; `nan`, `inf`, negativo e texto dão 422) devolve só os pontos novos (no máximo 1500). Cada chamada liga ou renova a **concessão de 15 s** do amostrador rápido; sem chamadas ele dorme (nenhuma leitura de /sys ou /proc). Várias abas compartilham o mesmo amostrador e o mesmo anel (1500 pontos = 5 min, separado do anel de 5 s). Limite por IP (balde de fichas, 20 chamadas/s, rajada de 40): acima disso, `429` com `Retry-After: 1`.

Resposta compacta em colunas (alinhadas ao `ts`):

```json
{"status": "ok|warming|off", "interval_s": 0.2, "lease_s": 15.0, "now": 1796422916170,
 "interfaces": [{"name": "enp2s0", "kind": "physical", "label": "Física (enp2s0)"}],
 "state": {"ifaces": {"enp2s0": "ok|unavailable"}, "cpu": "ok|unavailable", "mem": "ok|unavailable"},
 "cols": {"ts": [1796422917173, 1796422917373], "rx": {"enp2s0": [7244.9, 9769.3]}, "tx": {"enp2s0": [14351.2, 5604.2]},
          "cpu": [9.3, null], "mem": [47.8, 47.8]}}
```

- `ts` em milissegundos (época); `rx`/`tx` em bytes por segundo, taxa entre duas leituras vizinhas de 200 ms.
- `cpu` é a média de uma **janela deslizante de 1 s** (diferença de `/proc/stat` entre a leitura atual e a de ~1 s atrás), publicada a cada 200 ms. A média de uma janela de 200 ms é ruidosa (o defeito 92 % vs 14 % do btop no zlab-dashboard). Janela ainda não cheia (< 0,75 s), delta zero ou contador que diminuiu = `null`. `mem` é lida a cada 200 ms.
- `null` = lacuna real (leitura falhou, contador reiniciou): nunca zero inventado. Dois pontos a mais de 3 intervalos (600 ms) de distância nunca são ligados nem interpolados.
- `warming`: ainda sem ponto fresco (primeira chamada); `off`: amostrador desligado. API sem reiniciar: 404.
- Custo medido (30 s, 5 chamadas/s, conexão persistente, corpo incremental de ~440 B): ver [infra-rede.md](infra-rede.md).

### `GET /api/infra/live` (CPU e memória ao vivo)

Leitura pública; sem escrita. O mesmo amostrador de 5 s do tráfego lê `/proc/stat` e `/proc/meminfo` (só arquivo, nenhum comando) e a rota devolve o último ponto:

```json
{"cpu": {"percent": 14.2, "age_s": 3, "window_s": 5.0}, "cpu_state": "ok|stale|unavailable|unknown",
 "mem": {"percent": 41.0, "age_s": 3, "total_bytes": 16700000000, "available_bytes": 9800000000}, "mem_state": "ok|...",
 "sampled_at": "...", "interval_s": 5, "sampler": true}
```

- `cpu.percent` é a média real da janela entre duas leituras consecutivas de `/proc/stat` (100 * (1 - Δocioso/Δtotal), ocioso = idle + iowait), como o btop. Descarta o ponto se Δ total <= 0, contador diminuiu, dt <= 0 ou dt > 15 s. `window_s` é o dt real.
- `mem.percent` = 100 * (1 - MemAvailable / MemTotal).
- Falha de leitura: `*_state: "unavailable"` e o campo `null`; sem ponto fresco (mais de 15 s): `stale` e `null`; amostrador desligado ou recém-iniciado (ou API sem reiniciar: a rota nem existe, 404): `unknown`/`null`. Nunca zero inventado.
- O front usa estes valores no cartão CPU e Memória do dashboard e na aba Host ("média de 5 s"); sem a rota ou com falha, cai no `cpu_percent`/`mem_percent` do coletor `infra`, marcado "média 1 min do coletor / janela curta".

### `GET /api/infra/summary` (InfraPulse)

```json
{"sampled_at": "2026-12-04T14:00:00Z", "items": [
 {"id": "rede", "label": "Rede", "state": "ok", "level": "green", "reason": "2 componente(s) respondendo dentro das faixas",
  "observed_at": "2026-12-04T13:59:40Z", "age_s": 20, "detail_href": "#/infra"},
 {"id": "backup", "label": "Backup", "state": "stale", "level": "unknown", "reason": "coletor backups parado há 4 h", "observed_at": "...", "age_s": 14400, "detail_href": "#/infra"},
 {"id": "bancos", "label": "Bancos", "state": "na", "level": "unknown", "reason": "nenhum banco SQLite registrado", "observed_at": null, "age_s": null, "detail_href": "#/bancos"},
 {"id": "certificados", "label": "Certificados", "state": "na", "level": "unknown", "reason": "nenhum certificado monitorado", "observed_at": null, "age_s": null, "detail_href": "#/infra"},
 {"id": "quotas", "label": "Quotas", "state": "ok", "level": "yellow", "reason": "codex:tokens (monthly) em 75% do limite (aviso a partir de 70%)", "observed_at": "...", "age_s": 300, "detail_href": "#/infra"}]}
```

Sempre seis itens, nesta ordem (o sexto, `cofre`, entrou com a fase 3 do zvault: `na` sem configuração, aviso com o cofre trancado, `failed` com broker ou token indisponível; `detail_href` `#/infra/cofre`). `state`: `ok` (observação fresca), `unknown` (nunca observado), `stale` (dado velho: coletor parado, medição antiga ou relógio voltou), `failed` (coletor falhou) e `na` (não se aplica: sem alvo cadastrado ou sinal desligado na régua). `level` segue o RAG e **nunca é `green` com `state` diferente de `ok`**; `na` é sempre `unknown`. `observed_at`/`age_s`: última observação ok do coletor (na rede, o componente mais velho). Fontes: `rede` (acima), `backup` (pior serviço, régua `backup`), `bancos` (pior banco SQLite, régua `database`; sem banco registrado: `na`), `certificados` (hosts https de links `prod` de projetos não arquivados; **zero alvos = `na`**; senão o menor prazo, régua `cert`) e `quotas` (a pior janela diária/semanal/mensal entre provedores, régua `quota`; `1m` e `30m` são rate limit e ficam de fora, como no RAG).

### Outras mudanças

`GET /api/infra` ganha o bloco `network` (`state`, `level`, `reason`, `observed_at`, `age_s`, `stale`, `targets`, `targets_enabled`, `failing`, `tailscale`). `GET /api/today` ganha `network_alerts` e uma linha em `warnings` ("Rede em vermelho: ...") por componente em vermelho com dado fresco. `server_health` (servido em `/api/agent/context`) ganha `network` e `signals["infra.network"]` e vira `degraded` com rede em vermelho. `POST /api/sync` aceita `collector: "rede"`. A rede **não** entra no RAG por projeto (ver infra-rede.md).

## Infra, conhecimento e incidentes (tarefa 04)

### `GET /api/infra`

Só leitura. Blocos: `host` (último sample do `zlab-dashboard`: `state` ok|stale|indisponível|sem dado, `cpu_percent`, `mem_percent`, `disks`, `uptime_s`, `ts`, `age_s`, `stale`; stale = idade acima de 3x o intervalo de 1 min ou coletor fora de `ok`), `services` (`items`, `down`), `backups` (por serviço: `level`, `value.age_days`, `reason`), `certs` (por host: `days_left` recalculado de `not_after` com a hora atual, `level`), `quotas` (último valor por provider e window: `used`, `limit`, `pct`, `level`), `docker` (último estado do coletor: `total`, `running`, `down`), `deploys` (10 mais recentes: `project`, `ts`, `ref`, `source`, `ok`, `note`, `env` homol|prod, `commit_sha`, `job_id`) e `cofre`. `free_tiers`, `dns` e `terminal_web` vêm como `{"state":"não monitorado"}`; `cofre` como `{"state":"não monitorado","note":"zvault ainda não existe (projeto /data/git/z-one/z-vault)"}`.

Faixas: **configuráveis** (`/api/settings/thresholds`), a mesma régua do RAG dos projetos. Padrões de fábrica: backup <3 dias verde, 3 a 7 amarelo, >7 vermelho (mtime mais de 1 h no futuro: amarelo); cert >14 verde, 7 a 14 amarelo, <7 vermelho (vencido = dias negativos = vermelho); quota <70% verde, 70 a 90% amarelo, >90% vermelho (antes a tela Infra usava 80/90; agora segue [visoes.md](visoes.md)). Sinal desligado vem como `unknown` com motivo "desligado". Dado de coletor `stale`, `failed` ou nunca executado vira `unknown`, nunca verde.

O coletor `infra` lê `COCKPIT_ZLAB_SNAPSHOT_URL` (padrão `http://127.0.0.1:9087/snapshot`), que só pode apontar para loopback (senão `unavailable`, sem requisição), sem redirecionamento nem proxy, resposta de até 256 KB. Campo inválido (tipo trocado, NaN, Infinity, percentual fora de 0..100) vira NULL; `schema` diferente de 1 gera aviso. Amostras em `infra_samples`, retenção de 30 dias.

### `GET /api/knowledge?project=&kind=&q=&limit=`

Índice plano de metadados (`project`, `kind` adr|doc|runbook = origem, `path` relativo, `title`, `mtime`, `size`, `seen_at`) e, desde 06/12/2026, os campos do front matter dos nós de `.docs/` (`doc_id`, `doc_kind`, `summary`, `tags`, `parent`, `status`, `updated`) e `tokens` (estimativa, bytes / 3,5); doc legado ou ADR vem com eles `null`. O conteúdo nunca é guardado. `q` busca no título, no summary e no `doc_id` (LIKE com `%`, `_` e `\` escapados; máximo 100 caracteres, sem caracteres de controle, senão 422). `project` desconhecido: 404. O coletor `knowledge` (1 h) indexa `docs/adr/*.md`, `.docs/**/*.md` (recursivo, até 4 pastas, sem pasta symlink, sem nomes começados por `.` ou `_`), `docs/runbooks/*.md` e `RUNBOOK*.md` na raiz de cada projeto com caminho; não segue symlink para fora do projeto, ignora arquivo acima de 1 MB, fora de UTF-8 ou que não é regular, e remove do índice o que sumiu do disco. Desenho em [conhecimento.md](conhecimento.md).

### `GET /api/knowledge/tree?project=&depth=`

Árvore dos nós por projeto (só leitura, do banco): `{sampled_at, projects: [{project, root, orphans, legacy, count, tokens_total}]}`. Nó: `id`, `path`, `title`, `summary`, `kind` (do front matter), `status`, `tags`, `updated`, `bytes`, `tokens`, `issues` (quantidade), `children_count`, `children` (na ordem dos links do pai). `root` é o nó de `.docs/INDEX.md` (ou `null`); `orphans` são nós que a árvore não alcança (pai ausente ou ciclo adulterado); `legacy` são os docs sem front matter (`path`, `title`, `bytes`, `tokens`). `depth` 0 a 12 (padrão 12): abaixo dele `children` vem vazio e `children_count` diz quantos há. Sem `project`, todos. Projeto desconhecido: 404; parâmetro fora da regra: 422.

### `GET /api/knowledge/search?q=&tag=&project=&kind=&status=&limit=`

Busca nos docs de `.docs/` (nós e legados) sem acento e sem maiúscula: todas as palavras de `q` precisam aparecer em id, título, caminho, summary, tags ou no título de uma seção. `tag` repetível (E; até 8, `^[a-z0-9][a-z0-9-]{0,31}$`), `kind` (`index|guide|reference|decision|runbook|plan`), `status` (`draft|stable|deprecated`), `limit` 1 a 200 (padrão 50). Resposta `{count, total, results: [{project, id, path, title, summary, kind, status, tags, parent, bytes, tokens, score, sections: [{anchor, title, level, tokens}]}]}`; `sections` traz até 5 seções que casaram. Ordem: casamento no id/título antes de summary/tags. Entrada inválida: 422.

### `GET /api/knowledge/doc/{id}?project=&section=&toc=` · `GET /api/knowledge/doc?project=&path=&section=&toc=`

Um documento indexado: inteiro (sem o front matter), uma seção (`section` = âncora no padrão do GitHub, até 120 caracteres; a seção vai do título até o próximo de nível igual ou maior) ou só o mapa (`toc=1`, `content: null`). `project` é obrigatório (ids são únicos por projeto). Por id: só nós de `.docs/`; por `path`: qualquer caminho indexado (legado, ADR, runbook), comparado por igualdade com o índice. Resposta: `project`, `id`, `path`, `source` (adr|doc|runbook), `title`, `summary`, `kind`, `tags`, `parent`, `status`, `updated`, `bytes`, `tokens`, `sha256`, `mtime`, `indexed_at`, `stale_index` (arquivo mudou desde a coleta), `issues` (do `zk validate`), `toc` (`anchor`, `title`, `level`, `tokens`, `summary`), `section`, `content`, `content_bytes`, `content_tokens`.

Estas duas são as únicas rotas que leem arquivo no pedido: o caminho vem só da linha do índice (nunca do cliente), é recusado se absoluto, com `..` ou fora do projeto depois de resolvido, e o arquivo tem de ser regular, UTF-8 e até 256 KB. Erros: nó, caminho ou seção inexistentes, projeto sem caminho ou arquivo ausente/symlink para fora: 404; id relido diferente do pedido ("índice desatualizado"), caminho do índice inválido ou arquivo grande demais: 409; entrada fora da regra: 422. Nenhuma rota de conhecimento escreve (POST/PUT/PATCH/DELETE: 405); a gestão é fase 2 ([conhecimento/gestao.md](conhecimento/gestao.md)).

### `POST /api/events` (escrita) · `POST /api/events/{id}/resolve` (escrita) · `GET /api/events?open=1&kind=&project=&limit=`

Corpo do POST: `{ "kind": "incident|decision|note|alert", "severity": "info|warning|critical" (padrão info), "body": "1 a 4000 caracteres", "project": "slug opcional" }`; campo extra, valor fora da lista ou corpo maior: 422; projeto inexistente: 404; Exige `editar` em `servidor`. O corpo passa pelo `redact`. `resolve` marca `resolved_at`: id inexistente 404, já resolvido **409**. Incidente aberto conta no `load` até ser resolvido.

## Erros

| Código | Quando |
| --- | --- |
| 400 | PATCH sem nenhum campo; `from-template` com campo além de `template_id` |
| 409 | job não está `requested` (aprovar/rejeitar de novo, expirado ou rejeitado) |
| 428 | `deploy`/`restart_service`: falta o `confirm_token` (a resposta traz o token) |
| 403 | escrita com o serviço em modo somente leitura (`COCKPIT_READONLY=1`) |
| 404 | projeto não encontrado |
| 503 | banco ocupado (travado por outra escrita) ao cadastrar, alterar ou remover alvo de rede |
| 422 | campo desconhecido ou valor fora da lista (inclui `collector` inválido em `/api/sync`) |
| 202 | `POST /api/sync`: pedido gravado, ainda não executado |

## Planejado (ainda não existe)

Estas rotas são decisões tomadas, mas não estão implementadas. Não dependem de nada além de autenticação e do que está na tarefa correspondente.

| Rota | Para que | Tarefa |
| --- | --- | --- |
| `GET /api/projects/{slug}/decisions` | decisões (ADR) do projeto | 08 |
| `GET /api/alerts`, `PATCH /api/alerts/{id}` | alertas do sininho (fase 2 do plano 09: reconhecer, dispensar) | 09 |

Ver [arquitetura.md](arquitetura.md) para os componentes e [modelo-dados.md](modelo-dados.md) para as tabelas.

### Relógio das rotinas (linha de comando, sem rota HTTP)

`python -m server.routines --tick` (substitui `python -m server.task_cron`). Uma volta; imprime JSON
`{"fired": [ids de disparo], "skipped": n, "failed": n, "reconciled": n, "busy": bool, "elapsed_ms": n}`.
A ação `despachar_tarefas` mantém as regras do antigo cron de tarefas (seleção, permissão, tier, 24 h, 3 falhas do
agente), agora com `requested_by = "rotina:<nome da rotina>"`, `task_events.actor` igual e `source = "rotina"`;
o resultado compacto (`created`, `skipped_by_reason`, `paused_agents`, `stopped`) fica em `routine_runs.result_json`. Regras e
auditoria em `.docs/seguranca.md` (Rotinas e portão).
