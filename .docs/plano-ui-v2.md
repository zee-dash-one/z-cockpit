# Plano UI v2: princípios em todas as telas, atribuir tarefas, OpenCode, z-vault e senha

Data: 04/12/2026. Autor: planejador (Opus), a pedido do Hil ("sem parar até terminar; as decisões ficam por sua conta"). Execução delegada pela orquestradora a agentes Haiku/Sonnet/Opus, tarefa por tarefa, a partir dos arquivos `.todo/16-*` a `.todo/38-*`.

Norma de interface: [principios-ui.md](principios-ui.md). Este arquivo diz **o que** muda, **em que ordem** e **por quê**.

## 1. Visão

O cockpit fica com uma cara só: cada área abre num **dashboard de números e alertas**, as abas são **páginas**, o detalhe custa **mais um clique**, e o estado de qualquer coisa é **um elemento só** (ícone + cor + tempo) vindo de um helper único (`lib/status-ui.js`). Em cima disso, o Hil passa a **atribuir tarefas a agentes** a partir do projeto ou do agente em dois cliques, vê o **uso do OpenCode** na aba Quotas, e o ecossistema ganha um **cofre de segredos (z-vault)** com a mesma premissa de segurança do CUBU.

## 2. O que foi verificado (04/12/2026)

- Front `web/app`: 11 views, 25 libs, 16 arquivos de teste (`node --test`). Infra & Quotas já segue os princípios (dashboard, abas, detalhe com Voltar, meters nativos com faixa do usuário, busca com aliases e `/`, `whenBadge` de uma indicação por bloco).
- Inventário de chips: 109 chamadas `chip(`/`levelChip(`/`ageBadge(` em 15 arquivos (tabela em [principios-ui.md](principios-ui.md#inventário-de-chips-04122026-grep-chiplevelchipagebadge)).
- `app.js` envelhece os selos reescrevendo `el.lastChild.data` dos elementos com `data-age-s` (linha ~95): o novo componente de status precisa terminar num nó de texto.
- API: tarefas **não têm responsável** (`tasks` sem coluna de agente). Jobs da UI só por **modelo fixo** (`POST /api/jobs/from-template` aceita só `{template_id}`); `run_agent` (agent, tier, prompt, project) **não define diretório de trabalho**: "atribuir ao projeto X" hoje não faz o agente trabalhar em X. Agentes executáveis: `claude, codex, gemini, opencode, agy` (`server/jobs_core.py:AGENTS`); identidades com token ficam em `agents` (slugs como `claude-code`).
- OpenCode local: `~/.local/share/opencode/opencode.db` (v2.4.3). `session_message` (`type='assistant'`) traz `model.providerID`, `model.id`, `tokens.{input,output,reasoning,cache.read,cache.write}`, `cost` e `error.type`; há `provider.free-limit` (16 ocorrências, com `retryAfterMs`) e `provider.quota` (6). **O mesmo arquivo tem as tabelas `account` (access/refresh token) e `credential` (valor)**: o `zcockpit` não pode ganhar leitura dele. Uso agregado: `opencode/hy4-flash-free` 2575 respostas, `opencode/deepseek-v4.1-flash-free` 1730, alguns `google/*` pagos (custo > 0). O `agent-control.sh` já reporta `opencode` (só semanal, só o que passa pelo `agent-fallback.sh`) e o `rate-limiter.sh` reporta 1m/30m.
- OpenCode Zen (pesquisa rápida): **nenhum limite publicado** para modelos grátis; estouro devolve 429 `FreeUsageLimitError` ("Free usage limit reached", sugere assinar o OpenCode Go); a lista de modelos grátis muda. Fontes: [opencode.ai/docs/zen](https://opencode.ai/docs/zen), [opencode.ai/docs/go](https://opencode.ai/docs/en/go/), [issue #42074](https://github.com/anomalyco/opencode/issues/42074), [manifest.build 429](https://manifest.build/errors/opencode-zen/429-freeusagelimiterror-60fcef/). Sites de terceiros que citam "100 pedidos/dia" (opencode.asia) **não são confiáveis**. Aprofundar na tarefa 34.
- z-vault: repo local `/data/git/z-one/z-vault` com 1 commit só de documentação (`AGENTS.md`, `.docs/cofre.md`, `.todo/01..03`). **O remoto `git@github.com:zee-dash-one/z-vault.git` não existe** ("Repository not found"). Os documentos citam o caminho `/data/git/z-one/zvault` (errado: a pasta é `z-vault`).
- Senha: `/etc/z-cockpit/cockpit.env` em modo `stub` desde 04/12/2026 20:03 (-03). O retorno automático é o `zc-auth-revert.timer` **transitório** (`/run/systemd/transient/`, `OnActiveSec=1d`): copia `cockpit.env.bak-auth-local` e reinicia `z-cockpit.service`. **Um reboot antes de 05/12 20:03 cancela o retorno e o stub fica.** `z-cockpit-runner.timer` e `z-cockpit-agent-runner.timer` disparam a cada minuto.

## 3. Aplicação por tela (B)

Legenda: **E** = essencial (nível 0/1, visível), **S** = secundário (vai para aba ou detalhe), **C** = chips cortados, **A** = ações.

| Tela | E | S (mais cliques) | C | A |
| --- | --- | --- | --- | --- |
| **Hoje** | avisos; orbit; cartão Infra (1 status); Aprovações pendentes (contador + 3 primeiras, link para `#/agentes/fila`); incidentes (contador + 3) | atenções além de 5 ("ver todas" no Portfólio); carga cognitiva vira 1 cartão de número | `levelChip` por projeto → `status`; "job X"/"tarefa proposta" → texto + ícone; contadores → `countBadge` | nenhuma escrita (só links) |
| **Portfólio (lista)** | grade de cartões dos **ativos** (≤3): status de saúde, próxima ação, idade do último commit, ação "Atribuir tarefa" (onda 3); números no topo (ativos, parking lot, com alerta) | tabela do resto (parking lot) com busca inteligente | "ativo/parking lot" → seção; estágio → texto; `levelChip` → `status` | "Atribuir tarefa" (onda 3) |
| **Projeto (detalhe)** `#/portfolio/<slug>` | resumo: próxima ação editável, 1 status de saúde, contadores (tarefas abertas, propostas, bancos com problema), atalhos | abas `#/portfolio/<slug>/<aba>`: `tarefas`, `saude` (eixos RAG), `bancos`, `memoria`, `prds` | 3 chips do cabeçalho → 1 status + texto; "salvo" → texto de status | "Atribuir tarefa" (modal com projeto pré-preenchido), ativo, estágio |
| **Agentes** `#/agentes` | números (falhas 24 h, aguardando aprovação, rodando, quota mais alta); faixa Em alerta; **grade de cartões por agente executável** (última execução como status, até 3 meters de quota com faixa do usuário, "Atribuir tarefa") | abas: `fila` (jobs, aprovar/rejeitar, criar por modelo), `execucoes`, `propostas`, `acessos` (só leitura, link para `#/acessos`); detalhe `#/agentes/agente/<agente>` (execuções, tarefas atribuídas, concessões, link para a quota) | fila de 5 chips → cartões de número; tipo/escopo/slug → texto; estado de job/run → `flowState` | aprovar/rejeitar (fila), criar job de modelo, "Atribuir tarefa" |
| **Infra & Quotas** | já conforme | — | `stateChips` (2 chips) → `status(statusOf())`; "dado em dia" → check + tempo; fila de chips de bancos → números; coletores → status | sem mudança |
| **Conhecimento** | busca no índice (busca inteligente) | abas `incidentes` e `eventos` | tipo → texto; severidade → ícone de status | resolver incidente |
| **Configuração** | cartões por sinal com as faixas efetivas em números | — | "desligado" → texto | link para `/cockpit/config/` |
| **Tarefas** | tabela com busca inteligente (estado, prioridade, projeto, responsável), filtros em `sessionStorage`, contador de propostas | corpo da tarefa no diálogo | estado → `flowState`; origem → texto | 1 primária ("Editar"); "Mais": aprovar, mudar estado, atribuir (onda 3) |
| **Mudanças / PRDs** | seletor de projeto + tabela | texto do PRD no diálogo | tipo/ambiente → texto; estado do PRD → ícone | registrar, tornar vigente, substituir |
| **Bancos** | tabela com 1 status por linha, idade uma vez no cabeçalho | detalhe do motivo | 3 sinalizadores → 1 ícone + texto em "Observação" | registrar, checar, remover |
| **Acessos** | tabela de agentes e de concessões | — | escopo/ações → texto; revogado → status `fail` | criar, editar, revogar, token de uso único |
| **Login** (`web/login/`) | campo, erro em `role=alert`, foco no primeiro campo | — | — | entrar |

## 4. Atribuir tarefas a agentes (C)

### O que a API oferece hoje

`POST/PATCH /api/tasks` (com concessões), `GET /api/agent/context?project=` (tarefas do projeto para o agente), `GET /api/job-templates`, `POST /api/jobs/from-template` (só `{template_id}`), aprovação `POST /api/jobs/{id}/approve` (só humano `hil`, 428 + `confirm_token` nos tipos de confirmação dupla), runner executando `run_agent` aprovados.

### O que falta

1. **Responsável da tarefa** (`assigned_to`). Sem isso não há "atribuir".
2. **Execução ligada à tarefa e ao projeto**: modelo de job parametrizado por tarefa, prompt montado **pelo servidor**, diretório de trabalho do projeto no runner.

### Decisão: duas fases

- **3a, atribuição como dado (sem execução; sem mudar regra de segurança).** Coluna `tasks.assigned_to` (texto, nulo = ninguém), validada no servidor contra a união de `jobs_core.AGENTS` e `agents.slug` ativos. Muda por `PATCH /api/tasks/{id}` (exige `editar` no escopo; o Hil sempre pode) e entra em `POST /api/tasks`. Aparece em `GET /api/tasks` (filtro `assigned_to=`) e em `GET /api/agent/context` (lista "atribuídas a você" quando o pedido vem com token de agente). Tarefas 30 e 31.
- **3b, despacho (executa; exige o "sim" do Hil).** `POST /api/tasks/{id}/dispatch` com corpo **só** `{agent, tier}` (valores de listas fechadas), **só humano `hil`**. O servidor monta o prompt de um texto fixo + referência da tarefa (`<projeto>/<código>`, título; o corpo é lido pelo agente via `agent/context`), cria job `run_agent` em `requested` (a aprovação continua obrigatória) com `payload.task_id` e `payload.cwd_project`. O runner resolve `cwd = /data/git/z-one/<slug>` (realpath dentro da base, diretório existente) e grava `agent_runs.task`. Isso **amplia** a regra "a UI só cria job escolhendo o id de um modelo fixo" de `AGENTS.md` (a UI passa a escolher id de tarefa + agente; continua sem enviar texto). Por isso a tarefa 32 **só começa com o "sim" explícito do Hil** e a alteração do `AGENTS.md` é dele.

### UX

- **Atalho inline**: botão "Atribuir" na linha da tarefa (Tarefas, aba Tarefas do projeto, detalhe do agente) abre um menu (`<details>` nativo com botões) com os agentes; o último usado vem primeiro (`sessionStorage`). Um clique grava (`PATCH`). Sem confirmação: não executa nada e desfaz com outro clique ("Ninguém").
- **Modal curto** "Atribuir tarefa" no cartão do projeto e no cartão do agente: projeto (ou agente) já preenchido; escolher **tarefa aberta** existente ou **nova a partir de modelo** (texto do cliente: "Revisar segurança (somente leitura)", "Corrigir testes falhando", "Atualizar documentação", "Triagem das tarefas abertas", "Em branco"); agente; Salvar. Modelos de **texto de tarefa** ficam no cliente (`lib/task-templates.js`): são dado, como qualquer tarefa criada pela UI, não payload de job.
- **Execução (3b)**: no mesmo modal, caixa "Também pedir execução agora" (desmarcada por padrão). Marcada, depois de salvar chama `dispatch`; o job cai na fila `#/agentes/fila` com o selo "aguarda aprovação". A aprovação continua na fila, com o diálogo de confirmação já existente. Nunca há "executar sem aprovar".
- **Segurança**: agente com token pode mudar `assigned_to` se tiver `editar`; **não** pode despachar. Toda atribuição e despacho gravam `events` com ator.

## 5. OpenCode na aba Quotas (D)

### Pesquisa (tarefa 34)

Levantar, com fonte e data: modelos grátis atuais do Zen e do Go, limites publicados (diário, mensal, por minuto) ou a ausência deles, formato do erro de limite (`FreeUsageLimitError`, `provider.free-limit`, `retryAfterMs`), se existe API de uso/saldo por conta, e a política de "só aceita pedidos do próprio OpenCode". Resultado em `.docs/opencode-quotas.md`.

### Coletor (tarefa 35)

- **Fonte**: o `opencode.db` local, **lido como `melchior` pelo retrato do host** (padrão do `deploy/bin/host-snapshot.sh`), nunca pelo `zcockpit`. Um script fixo (`deploy/bin/opencode-usage.py`, Python `-I`, só stdlib) abre o banco em `mode=ro` com `PRAGMA query_only=ON` e faz **uma consulta só**, que toca apenas `session_message`, com colunas explícitas via `json_extract` (`time_created`, `model.providerID`, `model.id`, `tokens.*`, `cost`, `error.type`, `error.retryAfterMs`). Nunca lê `account`, `credential`, conteúdo, título, diretório nem ids de sessão.
- **Saída**: `/opt/data/z-cockpit/host/opencode-usage.json` (agregado, `v: 1`): por janela (`daily`, `weekly`, `monthly`, fuso local) `requests`, `tokens_in`, `tokens_out`, `free_requests`, `paid_requests`, `free_limit_hits`, `last_free_limit_at`, `retry_after_ms_max`, `cost_usd`, e `top_models` (até 5: provedor, id validado por regex, pedidos). Grátis = id terminado em `-free` nos provedores `opencode`/`opencode-go`.
- **Coletor**: `server/collectors/quotas.py` ganha a terceira fonte "opencode-usage" (validação estrita, valores fora de faixa viram aviso, formato estranho invalida o arquivo). Grava `opencode:requests` e `opencode:tokens` em `daily|weekly|monthly` com `lim = 999999999` (**sem limite publicado**: o front mostra "sem limite") e `opencode:free_hits` em `daily`. Com o retrato fresco (< 15 min), as linhas `opencode:*` do `agent-control` são ignoradas (o banco local vê todo o uso; o `agent-control` só o que passou pelo fallback); sem retrato, valem as do `agent-control`. 1m/30m do `rate-limiter` continuam.
- **Front (tarefa 36)**: métrica `free_hits` com nome "Limite grátis atingido", em número (nunca meter); maior que zero no dia = glifo de alerta e "espere N min" a partir de `retry_after_ms_max`. Alias de busca "zen", "go", "free", "gratis" para `opencode`.
- **Faixa**: não há teto, então nada de cor por percentual. Um teto configurável pelo usuário (ex.: pedidos/dia) fica como decisão aberta do Hil; nunca fixo no código.

## 6. z-vault (E)

### Premissa de segurança encontrada (CUBU: Thalamus e Anima)

Fontes: `z-bots/core/thalamus/docs/adr/0007-chave-propria.md`, `adr/0008-poder-dentro-da-caixa.md`, `z-bots/docs/cofre-de-segredos.md`, `core/anima/src/anima/keys/secrets.py`, memórias `seguranca/gate-rotacao-chaves`, `anima/licao-tokens-cubu`, `seguranca/credencial/licao-segredo-no-chat`, e o desenho já existente em `z-vault/.docs/cofre.md`.

| # | Premissa | Como o z-vault atende |
| --- | --- | --- |
| P1 | **Segredo nunca chega ao agente/modelo.** O agente pede o uso, não recebe o valor (ADR 0008 inv. 9). | Agentes não têm rota de leitura; o cockpit só guarda nome e `ref` (`z-vault://proj/env/KEY`); `get` da CLI só escreve num TTY. |
| P2 | **Cifrado em repouso, chave fora do banco e do Git; falha fechada** (`VaultDisabled`). | AES-256-GCM por valor; chaves só no arquivo de chaves cifrado pela senha; sem chave, todas as operações levantam `VaultLocked`. |
| P3 | **Separação de poderes por tokens derivados (HMAC)**: quem guarda/lista não lê; quem lê não escreve. | `admin_token`/`consumer_token` derivados da chave admin (desenho existente); broker (fase 2) só recebe chave de dados + `consumer_token`. |
| P4 | **Listagem só metadados; nada de valor em erro, log ou resposta**; `no-store`. | `list` devolve chave, ambiente, sensibilidade, datas; exceções nunca carregam valor (teste red). |
| P5 | **Auditoria sem valor** (ator, ação, resultado, hora). | Tabela `audit` com encadeamento de hash (adulteração detectável); sem valor nem fingerprint completo. |
| P6 | **Regras de segurança em código, fora do modelo; aprovação humana para o irreversível, imposta por quem guarda.** | Escrita, rotação e apagar só pela CLI local com a senha do Hil; nenhuma rota/botão/job de escrita no cockpit. |
| P7 | **Rotação por sistema fora das LLMs, rodado pelo Hil com confirmação digitada; agentes não executam nem leem a saída.** | `rotate` e `passwd` exigem TTY + senha; testes de agente usam banco temporário e senha sintética; nenhum agente toca `/opt/data/z-vault`. |
| P8 | **Identidade imposta pela infraestrutura, não declarada pelo chamador** (`X-Cubu-Tenant` do relay). | Fase 2: socket UNIX com checagem de `SO_PEERCRED` (uid) além do `consumer_token`. |
| P9 | **Raio de explosão mínimo**: banco, processo, chave e token próprios; não reutilizar `ANIMA_KEYS_SECRET`. | Repositório, banco (`/opt/data/z-vault/vault.db`), arquivo de chaves e processo próprios. |
| P10 | **Segredo colado no chat = queimado.** | Documentado no `AGENTS.md` do z-vault: valor que passou por chat/log é rotacionado. |

### Modelo de ameaça

1. **Agentes rodam como `melchior`** (Claude Code, Codex, OpenCode, runner de agentes) e leem qualquer arquivo desse usuário, inclusive `/opt/data/z-vault/*` se o dono for `melchior`. Por isso os arquivos em repouso só abrem com a senha do Hil.
2. **Qualquer cliente da LAN/Tailscale alcança o cockpit** (e, no modo `stub`, é o dono). Por isso o cockpit nunca recebe valor nem chave, só referência e metadados.
3. **Exfiltração do banco, do WAL ou de backup**: cifrado por valor, com AAD; o arquivo de chaves exige a senha (scrypt torna força bruta cara).
4. **Processo do broker comprometido (fase 2)**: tem a chave de dados e lê o que decifra; não tem a chave admin, então não escreve nem rotaciona. Auto-lock reduz a janela.
5. **Injeção de prompt** levando um agente a pedir valores: não há rota de leitura para agente; a CLI só entrega valor num TTY; segredo que passou por chat/log é tratado como queimado (P10).
6. **Adulteração da auditoria**: encadeamento de hash torna a alteração detectável (`audit verify`).

**Quem decifra:** na fase 1, só o processo da CLI, durante um comando, com a senha digitada pelo Hil (as chaves saem da memória ao terminar). Na fase 2, também o broker, com a chave de dados entregue por `unlock`, **nunca** com a chave admin. O cockpit e os agentes nunca decifram.

### Fase 1 implementável (decisões tomadas)

- **Onde vive**: `/data/git/z-one/z-vault` (já existe, git próprio, como o zui). Pacote `zvault/`, testes em `tests/blue` e `tests/red`.
- **Runtime e dependências**: Python do sistema (`/usr/bin/python3`, 3.14) + `python3-cryptography` 46 **do pacote da distro, já instalado** (atualizado pelo apt, sem pip, sem venv). Justificativa: AES-GCM e Fernet não existem na stdlib; `hashlib.scrypt` existe. Nada novo é instalado.
- **Cifra**: **AES-256-GCM** (`cryptography...AESGCM`), nonce aleatório de 12 bytes por valor, **AAD = `zvault:v1|<namespace>|<env>|<key>`**. Substitui o Fernet do desenho antigo: com Fernet, quem tem escrita no banco pode trocar o cifrado de uma linha por outro e o cofre decifra sem perceber; com AAD a troca falha.
- **Chaves**: duas chaves aleatórias de 32 bytes (dados e admin), geradas no `init`, guardadas **só** em `/opt/data/z-vault/keys.enc` (0600, diretório 0700), cifradas com uma KEK derivada da **senha do Hil** por `hashlib.scrypt` (n=2^17, r=8, p=1, sal de 16 bytes, `maxmem` 256 MiB) e AES-GCM (AAD `zvault-keys:v1`). Motivo: os agentes rodam como `melchior`; com a senha só na cabeça do Hil, ler os arquivos não basta.
- **Destravar**: a senha **só** por `getpass` num TTY (`sys.stdin.isatty()` obrigatório; sem variável de ambiente, sem argumento, sem arquivo). Fase 1 = cada comando pede a senha e descarta as chaves ao terminar. Fase 2 = `unlock` entrega a chave de dados ao broker.
- **Fingerprint**: `HMAC-SHA256(chave_admin, "fp|" + valor)[:8]` em hex. Substitui "4 primeiros caracteres + hash" do desenho antigo, que vaza parte do segredo.
- **Armazenamento**: SQLite `vault.db` (0600): `entries(namespace, env, key, nonce, value_enc, sensitivity, created_at, updated_at, rotated_at, last_used_at, rotate_days)`, `audit(id, ts, actor, action, namespace, env, key, result, prev_hash, row_hash)`, `meta(schema_version)`. Migração idempotente.
- **CLI mínima**: `zvault init | set <ns> <env> <KEY> | get <ns> <env> <KEY> | list [ns] [env] | rotate <ns> <env> <KEY> | delete | passwd | audit verify`. `set` lê o valor por `getpass` (nunca argumento). `get` recusa se a saída não for um TTY. `rotate` gera `secrets.token_urlsafe(32)` e mostra só o fingerprint. `prod` exige digitar o nome da chave para confirmar em `get`/`delete`.
- **Integração com o cockpit**: só referência por nome (`z-vault://<ns>/<env>/<KEY>`), presença e datas (fase 3, já planejada em `.todo/07-cofre.md` e `z-vault/.todo/03`). Nunca valor na API ou na UI.
- **O que o Hil precisa criar**: (1) o repositório vazio `zee-dash-one/z-vault` no GitHub (privado) e então `git push -u origin main` na pasta; (2) rodar `zvault init` uma vez, no terminal dele, escolhendo a senha; (3) guardar a senha no Bitwarden dele (item `z-vault (Hil)`).

## 7. Senha do cockpit (F)

Pendência com plano na tarefa [16](../.todo/16-senha-reativar-e-mitigacao-stub.md). Resumo: enquanto o `stub` durar, **qualquer cliente da LAN ou do Tailscale vira `hil`** (o `X-Actor` não é prova): pode criar job de modelo (inclusive `restart-cockpit`), aprovar (o `confirm_token` vai para quem chama) e o runner executa no minuto seguinte. Mitigação recomendada ao Hil: **parar `z-cockpit-runner.timer` e `z-cockpit-agent-runner.timer` durante a janela** (ele mesmo, não um agente), não aprovar job, não criar token de agente; antes de um reboot, voltar o env à mão (o timer de retorno é transitório). Depois do retorno: conferir modo `local`, auditar `jobs`, `agent_grants`, `agents` e `events` criados na janela, religar os timers.

## 8. Ondas de execução

Regra de concorrência (**obrigatória**): duas tarefas da mesma onda **nunca** tocam o mesmo arquivo; **os agentes executores não commitam**. A orquestradora commita uma tarefa por vez (`git add <caminhos da tarefa>`, nunca `-A`; `git pull --rebase` antes do `push`), na ordem em que terminam. O `AGENTS.md`, o `.docs/README.md` e o `.todo/README.md` não são tocados por nenhuma tarefa (são do Hil/outro agente). Nenhuma tarefa publica (`deploy/publish-web.sh`) nem reinicia serviço: a lista do que o Hil precisa rodar sai no relatório final de cada tarefa.

| Onda | Tarefas (paralelas dentro da onda) | Pré-requisito |
| --- | --- | --- |
| 0 | **16** senha/stub (Hil) | agora |
| 1 | **17** status-ui · **18** busca genérica · **19** rotas com abas · **30** `assigned_to` (backend) · **34** pesquisa OpenCode · **37** z-vault docs | — |
| 1b | **35** coletor OpenCode (após 34) · **38** z-vault fase 1 (após 37) | 34, 37 |
| 2 | **20** Hoje · **21** Infra · **22** Portfólio · **23** Agentes · **24** Conhecimento · **25** Configuração · **26** Tarefas/Mudanças/PRDs · **27** Bancos/Acessos · **28** Login · **36** OpenCode no front (após 35) | 17, 18, 19 |
| 2z | **29** fechamento da onda 2 (CSS, docs, checklist) | toda a onda 2 |
| 3 | **31** UI de atribuição (3a) | 29, 30 |
| 3b | **32** despacho no servidor (só com "sim" do Hil) → **33** UI de despacho | 31; decisão do Hil |

### Dono de cada arquivo compartilhado

| Arquivo | Dono (única tarefa que edita) |
| --- | --- |
| `web/app/lib/ui.js`, `web/app/app.css` | 17 (onda 1) e 29 (onda 2z); 31/33 só criam CSS novo se 29 já fechou |
| `web/app/lib/quota-ui.js` | 17 (onda 1), 36 (onda 2) |
| `web/app/lib/quota-search.js` | 18 (onda 1), 36 (onda 2) |
| `web/app/lib/quota-view.js` | 36 |
| `web/app/lib/router.js`, `web/app/app.js`, `web/app/index.html` | 19 |
| `web/app/lib/pulse-ui.js` | 20 |
| `web/app/lib/infra-dash.js`, `views/infra.js` | 21 |
| `views/portfolio.js` | 22 (onda 2), depois 31, depois 33 |
| `views/agentes.js` | 23 (onda 2), depois 31, depois 33 |
| `views/tarefas.js` | 26 (onda 2), depois 31 |
| `.docs/app-web.md`, `.todo/14-app-web.md` | 29 (e 31/33 ao fim de cada uma) |
| `.docs/api.md`, `.docs/modelo-dados.md`, `db/schema.sql`, `server/api_tasks.py`, `server/api_context.py` | 30, depois 32 |
| `server/collectors/quotas.py`, `deploy/bin/host-snapshot.sh` | 35 |
| `/data/git/z-one/z-vault/**` | 37, depois 38 |

## 9. Riscos

| Risco | Mitigação |
| --- | --- |
| Agente Haiku com pouco contexto quebra o envelhecimento dos selos | contrato do `status()` (termina em nó de texto, mesmos `data-age-*`) com teste em `test/status-ui.test.js` |
| Trocar chips apaga a invariante "nunca verde sem `state=ok`" | `statusOf` porta os casos de `test/pulse.test.js`; aceite exige a tabela inteira |
| Edição paralela do mesmo arquivo | tabela de donos acima; executor não commita |
| Rotas novas quebram links existentes (`#/infra-quotas`, `#/memoria/<slug>`) | tarefa 19 mantém aliases e testa os antigos |
| Despacho vira execução sem aprovação | job sempre nasce `requested`; só `hil` despacha; testes red de agente tentando despachar e de corpo com campo extra |
| `cwd` do runner escapa da base | realpath + prefixo `/data/git/z-one/` + diretório existente, revalidado no runner; teste red com `..` e symlink |
| Coletor OpenCode lê token do `opencode.db` | consulta fixa só em `session_message`; teste red que falha se o SQL citar `account`/`credential`; leitura como `melchior` no retrato, não pelo `zcockpit` |
| Formato do `opencode.db` muda numa versão nova | script falha fechado (arquivo antigo envelhece e vira "desatualizado"), aviso no coletor |
| Senha do z-vault perdida | sem recuperação por desenho; o Hil guarda no Bitwarden; `passwd` troca a senha sem re-cifrar valores |
| Stub esquecido após reboot | tarefa 16: voltar à mão antes de reboot; conferência pós-janela |

## 10. Decisões que tomei pelo Hil (e por quê)

1. **Um componente de status** (`lib/status-ui.js`) no lugar de chips de estado/idade, com "em dia" = "ok". Pedido explícito; evita 109 variações.
2. **Rotas de detalhe**: `#/portfolio/<slug>/<aba>`, `#/agentes/<aba>`, `#/agentes/agente/<agente>`, `#/conhecimento/<aba>`. Segue o desenho de `#/infra/<aba>/<item>`.
3. **Cartões por agente executável** (`claude, codex, gemini, opencode, agy`) na tela Agentes; identidades com token ficam na aba Acessos. É o que tem quota e execução.
4. **`assigned_to` aceita agente executável ou slug de agente ativo**, sem chave estrangeira: cobre quem executa e quem só lê o contexto.
5. **Atribuição (3a) antes do despacho (3b)**: entrega valor sem mexer em regra de segurança.
6. **Modelos de tarefa no cliente** (texto de tarefa é dado, não payload).
7. **Menu de ação em `<details>` nativo**: o zui não tem menu; `<details>` é acessível e sem dependência.
8. **CSS só nas tarefas 17 e 29**: as views da onda 2 usam classes existentes; o que faltar vai numa lista para a 29.
9. **OpenCode lido como `melchior` no retrato do host**, não pelo `zcockpit`: o banco tem tokens.
10. **OpenCode sem teto**: "sem limite" até haver limite publicado ou o Hil definir um.
11. **z-vault com AES-GCM + AAD**, chaves cifradas por scrypt da senha do Hil, Python e `cryptography` do sistema; fingerprint por HMAC. Fecha as pendências da fase 1 do próprio z-vault e corrige o risco de troca de cifrados do Fernet.
12. **Executores não commitam**; a orquestradora commita em série.
13. **Commits com o trailer do modelo real** (Opus 5.5 neste plano), não o que foi pedido por engano no prompt.

## 11. Decisões que realmente exigem o Hil

1. **Despacho (3b)**: "sim" para ampliar a regra de jobs da UI (id de tarefa + agente, prompt montado pelo servidor, `cwd` do projeto) e atualizar o `AGENTS.md`.
2. **Criar o repositório `zee-dash-one/z-vault`** no GitHub e escolher a senha do cofre.
3. **Senha do cockpit**: parar os timers do runner durante o stub; confirmar o retorno ao `local`.
4. (Opcional) Teto de uso diário do OpenCode como faixa do usuário.
5. Publicar e reiniciar ao fim de cada onda (`deploy/publish-web.sh`; `z-cockpit.service` só nas tarefas 30, 32, 35).

## 12. Pendências fora das tarefas

- Indexar os arquivos novos (`principios-ui.md`, `plano-ui-v2.md`, `.todo/16..38`) em `.docs/README.md`, `AGENTS.md` e `.todo/README.md` (donos: Hil/outro agente).
- Corrigir no z-vault o caminho `/data/git/z-one/zvault` → `z-vault` (tarefa 37).
